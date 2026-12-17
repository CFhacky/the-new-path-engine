"""Source-bound Almanac spells stay attached to the exact selected weapon."""
import copy
import hashlib
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import fight
from native_gate import NATIVE, kernel
from scripts import abilities, encounter_handoff
from scripts.importers import translated
from test_characters import card


BOOK = "Mordenkainen's Almanac of Adventurers (5e, 3pp)"
ORDINARY_HIT = [[20, 13], [6, 6], [6, 6], [6, 6], [8, 4]]
WAIT = {"main": "pass", "swift": "pass"}
CAST = dict(WAIT, main="Cast Boon")
STRIKE = dict(WAIT, main="Sword", target="Guard")


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class WeaponBoons(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def fixture(self, tape, *, spell="Fire Boon", level=1, concentration=0):
        def form(item, other):
            return dict(item=item, choices=[other], item_source=dict(
                name="Constructed weapon identity: " + item,
                sha256=hashlib.sha256(item.encode()).hexdigest(),
                url="https://www.d20srd.org/srd/equipment/weapons.htm"))

        def profile(form):
            return dict(time="main", forms=[form], effects=[dict(op="profile", accuracy=12, dice="1d8", bonus=1)])

        caster = card("Caster", hp=60, ac=15, touch=12, initial_form="sword",
                      forms={"sword": form("Iron Sword", "mace"), "mace": form("Copper Mace", "sword")},
                      pools={"spell slot": {"max": 1}},
                      abilities={"Cast Boon": {"translated_boon": spell, "book": BOOK,
                                               "params": {"spell_level": level, "cost": {"spell slot": 1},
                                                          "concentration": concentration}},
                                 "Sword": profile("sword"), "Mace": profile("mace")})
        self.assertTrue(caster["ready"], caster["errors"])
        guard, _ = fight.sheet("hobgoblin", {})
        guard["card"].update(hp=100, max_hp=100)
        people = [dict(id="Caster", team="a", position=[0, 0, 0]),
                  dict(id="Guard", team="b", position=[5, 0, 0])]
        state = fight.r.start([caster, guard], people, 0, scoped=True)
        state.update(order=[0, 1], tape=tape, cursor=0)
        return state

    def both(self, state, plan):
        result = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
        self.assertEqual(result, fight.r.step(copy.deepcopy(state), plan))
        return result

    def cast_boon(self, state):
        state, cast = self.both(state, CAST)
        self.assertIn(dict(actor=0, ability="Cast Boon", time="main", cost={"spell slot": 1}), cast["events"])
        self.assertEqual(cast["dice"], [])
        self.assertEqual(state["units"][0]["left"]["spell slot"], 0)
        state, _ = self.both(state, WAIT)
        return state

    def attack_after_cast(self, state):
        return self.both(self.cast_boon(state), STRIKE)

    def record_cast_and_attack(self, state):
        plans = [CAST, WAIT, STRIKE]
        return fight.combat_log.record(state, lambda _, history: [plans[len(history)]], limit=3, retained=True)

    @staticmethod
    def strike(log):
        return next(event for event in log["events"] if "damage_dealt" in event)

    def test_source_levels_types_and_upcast_dice(self):
        cases = (("Fire Boon", 1, "fire", 6), ("Force Boon", 3, "force", 8), ("Ice Boon", 1, "cold", 6),
                 ("Lightning Boon", 1, "electricity", 6), ("Necrotic Boon", 2, "negative", 6),
                 ("Psychic Boon", 3, "psychic", 8), ("Thunder Boon", 2, "sonic", 6))
        for spell, level, kind, die in cases:
            for slot, rolls in ((level, [2]), (level + 2, [2, 3])):
                with self.subTest(spell=spell, slot=slot):
                    tape = ORDINARY_HIT + [[die, face] for face in rolls]
                    state = self.fixture(tape, spell=spell, level=slot)
                    final, log = self.attack_after_cast(state)
                    strike = self.strike(log)
                    self.assertEqual(strike["riders"], [dict(kind=kind, raw=sum(rolls), applied=sum(rolls))])
                    self.assertEqual(strike["damage_dealt"], 5 + sum(rolls))
                    self.assertEqual(final["units"][0]["left"]["spell slot"], 0)
                    self.assertEqual(log["dice"], tape)

    def test_other_weapon_stays_ordinary_and_source_weapon_keeps_its_boon(self):
        tape = ORDINARY_HIT + ORDINARY_HIT + [[6, 3]]
        state = self.fixture(tape)
        state, _ = self.both(state, CAST)
        state, _ = self.both(state, WAIT)
        state, _ = self.both(state, dict(WAIT, form="mace"))
        state, _ = self.both(state, WAIT)
        state, log = self.both(state, dict(main="Mace", swift="pass", target="Guard"))
        self.assertEqual(self.strike(log)["damage_dealt"], 5)
        state, _ = self.both(state, WAIT)
        state, _ = self.both(state, dict(WAIT, form="sword"))
        state, _ = self.both(state, WAIT)
        state, log = self.both(state, dict(main="Sword", swift="pass", target="Guard"))
        self.assertEqual(self.strike(log)["damage_dealt"], 8)
        self.assertEqual(state["units"][0]["weapon_boon"]["item"], "Iron Sword")

    def test_damage_breaks_the_boon_through_normal_concentration(self):
        tape = [[20, 17], [6, 6], [6, 6], [6, 6], [8, 3], [20, 1]] + ORDINARY_HIT
        state = self.fixture(tape, spell="Thunder Boon", level=2)
        state, _ = self.both(state, CAST)
        state, log = self.both(state, dict(main="Longsword", swift="pass", target="Caster"))
        check = next(event for event in log["events"] if "maintained" in event)
        self.assertEqual((check["concentration"], check["dc"]), (1, 16))
        self.assertNotIn("weapon_boon", state["units"][0])
        _, log = self.both(state, dict(main="Sword", swift="pass", target="Guard"))
        self.assertEqual(self.strike(log)["damage_dealt"], 5)

    def test_elemental_boons_keep_fixed_duration_after_damage(self):
        incoming = [[20, 17], [6, 6], [6, 6], [6, 6], [8, 3]]
        for spell in ("Fire Boon", "Ice Boon", "Lightning Boon"):
            with self.subTest(spell=spell):
                state = self.fixture(incoming + ORDINARY_HIT + [[6, 3]], spell=spell)
                state, _ = self.both(state, CAST)
                state, log = self.both(state, dict(main="Longsword", swift="pass", target="Caster"))
                self.assertEqual(log["dice"], incoming)
                self.assertIsNone(state["units"][0]["weapon_boon"]["concentration"])
                self.assertFalse(any("maintained" in e for e in log["events"]))
                _, log = self.both(state, STRIKE)
                self.assertEqual(self.strike(log)["damage_dealt"], 8)

    def test_psychic_boon_respects_mind_affecting_immunity(self):
        for defenses in ({"effect_immunities": ["mind_affecting"]}, {"type": {"type": "undead", "subtypes": []}}):
            with self.subTest(defenses=defenses):
                state = self.fixture(ORDINARY_HIT + [[8, 4]], spell="Psychic Boon", level=3)
                state["sheets"][1]["card"].update(defenses)
                _, log = self.attack_after_cast(state)
                strike = self.strike(log)
                self.assertEqual(strike["riders"], [dict(kind="psychic", raw=4, applied=0)])
                self.assertEqual(strike["damage_dealt"], 5)

    def test_reject_below_level_and_weapon_without_provenance(self):
        with self.assertRaisesRegex(ValueError, "listed level"):
            translated.compile_boon("Force Boon", book=BOOK, spell_level=2, cost={"slot": 1}, concentration=0)
        state = self.fixture([])
        del state["sheets"][0]["card"]["forms"]["sword"]["item_source"]
        before = copy.deepcopy(state)
        for resolve in (fight.r.step, fight.kernel_bridge.default_step):
            with self.assertRaisesRegex(ValueError, "sourced equipped weapon"):
                resolve(state, CAST)
            self.assertEqual(state, before)

    def test_resistance_uses_the_boons_type_and_it_expires_after_ten_rounds(self):
        state = self.fixture(ORDINARY_HIT + [[6, 4]] + ORDINARY_HIT)
        state["sheets"][1]["card"]["resistance"] = {"fire": "immune"}
        state, log = self.attack_after_cast(state)
        self.assertEqual(self.strike(log)["riders"], [dict(kind="fire", raw=4, applied=0)])
        for _ in range(17):
            state, _ = self.both(state, WAIT)
        state, log = self.both(state, dict(main="Sword", swift="pass", target="Guard"))
        self.assertEqual(log["round"], 11)
        self.assertEqual(self.strike(log)["damage_dealt"], 5)
        self.assertNotIn("weapon_boon", state["units"][0])

    def test_retained_upcast_replays(self):
        tape = ORDINARY_HIT + [[8, 2], [8, 5]]
        state = self.fixture(tape, spell="Force Boon", level=5)
        trace, after, initial = self.record_cast_and_attack(state)
        self.assertEqual(after["units"][1]["native"]["hp"], 88)
        self.assertFalse(fight.combat_log.replay(trace, initial)["diverged"])

    def test_compiled_boon_cannot_share_a_turn_with_a_standard_attack(self):
        plan = dict(STRIKE, swift="Cast Boon")
        state = self.fixture([])
        for resolve in (fight.r.step, fight.kernel_bridge.default_step):
            before = copy.deepcopy(state)
            with self.assertRaisesRegex(ValueError, "swift"):
                resolve(state, plan)
            self.assertEqual(state, before)

    def test_legacy_swift_boon_replays_with_its_retained_rule(self):
        state = self.fixture(ORDINARY_HIT + [[6, 3]])
        old_rule = state["sheets"][0]["rules"]["Cast Boon"]
        old_rule["time"] = "swift"
        old_rule["effects"][0]["concentration"] = 0
        plan = dict(STRIKE, swift="Cast Boon")
        trace, final, initial = fight.combat_log.record(state, lambda *_: [plan], limit=1, retained=True)
        self.assertEqual(final["units"][1]["native"]["hp"], 92)
        self.assertFalse(fight.combat_log.replay(trace, initial)["diverged"])

    def test_nested_boon_effect_needs_a_direct_cast(self):
        state = self.fixture([])
        rules = state["sheets"][0]["rules"]
        boon = rules["Cast Boon"]["effects"][0]
        with self.assertRaisesRegex(ValueError, "cast directly"):
            abilities.validate_effect(boon, set(), depth=1)
        rules["Sword"]["effects"][0]["on_hit"] = [boon]
        with self.assertRaisesRegex(fight.kernel_bridge.Unsupported, "cast directly"):
            fight.kernel_bridge.default_step(state, WAIT)

    def test_thunder_hit_pushes_five_feet_and_stops_later_melee_swings(self):
        tape = ORDINARY_HIT + [[6, 2]]
        state = self.fixture(tape, spell="Thunder Boon", level=2)
        state["sheets"][0]["rules"]["Sword"]["effects"][0]["offsets"] = [0, 0]
        final, log = self.attack_after_cast(state)
        pushed = next(e for e in log["events"] if "thunder_push" in e)
        self.assertEqual((pushed["origin"], pushed["destination"]), ([5, 0, 0], [10, 0, 0]))
        self.assertEqual(final["actors"][1]["position"], [10, 0, 0])
        self.assertEqual(final["units"][1]["native"]["hp"], 93)
        self.assertEqual(sum("damage_dealt" in e for e in log["events"]), 1)
        self.assertEqual(log["dice"], tape)

    def test_thunder_leaves_a_blocked_route_explicit_in_the_trace(self):
        state = self.fixture(ORDINARY_HIT + [[6, 2]], spell="Thunder Boon", level=2)
        state["zones"] = [dict(min=[7, -2, 0], max=[8, 2, 2], tags=["solid"])]
        final, log = self.attack_after_cast(state)
        pushed = next(e for e in log["events"] if "thunder_push" in e)
        self.assertEqual(pushed["reason"], "blocked forced route")
        self.assertEqual(final["actors"][1]["position"], [5, 0, 0])
        self.assertEqual(final["units"][1]["native"]["hp"], 93)

    def test_necrotic_reduces_maximum_by_the_full_applied_hit(self):
        for immune, expected_damage in ((False, 7), (True, 5)):
            with self.subTest(immune_to_negative=immune):
                state = self.fixture(ORDINARY_HIT + [[6, 2]], spell="Necrotic Boon", level=2)
                if immune:
                    state["sheets"][1]["card"]["resistance"] = {"negative": "immune"}
                final, log = self.attack_after_cast(state)
                strike = self.strike(log)
                expected_maximum = 100 - expected_damage
                self.assertEqual(strike["necrotic_boon"],
                                 dict(damage=expected_damage, before=100, after=expected_maximum))
                guard = final["units"][1]
                self.assertEqual((guard["native"]["hp"], guard["native"]["max_hp"], guard["permanent_hp_loss"]),
                                 (expected_maximum, expected_maximum, expected_damage))

    def test_necrotic_maximum_and_cumulative_loss_survive_the_real_handoff(self):
        state = self.fixture(ORDINARY_HIT + [[6, 2]], spell="Necrotic Boon", level=2)
        trace, final, initial = self.record_cast_and_attack(state)
        record = encounter_handoff.export(trace, initial, final, authority="simulation", encounter="Necrotic Boon")
        self.assertEqual(record["actors"][1]["permanent_hp_loss"], {"before": 0, "after": 7})
        opening = self.fixture([], spell="Necrotic Boon", level=2)
        next_fight = encounter_handoff.load(record, opening, authority="simulation")
        guard = next_fight["units"][1]
        self.assertEqual((guard["native"]["max_hp"], guard["permanent_hp_loss"]), (93, 7))
        self.assertFalse(fight.combat_log.replay(trace, initial)["diverged"])

    def test_necrotic_records_cases_that_need_a_maximum_hp_ruling(self):
        for status, reason in (("nonlethal", "nonlethal damage"), ("intrinsic-zero", "maximum would reach zero")):
            with self.subTest(status=status):
                state = self.fixture(ORDINARY_HIT + [[6, 2]], spell="Necrotic Boon", level=2)
                state = self.cast_boon(state)
                if status == "nonlethal":
                    state["sheets"][0]["rules"]["Sword"]["effects"][0]["nonlethal_packets"] = ["base"]
                else:
                    state["units"][1]["con_hp"] = 93
                final, log = self.both(state, STRIKE)
                guard = final["units"][1]
                self.assertEqual(self.strike(log)["necrotic_boon"], dict(damage=7, before=100, reason=reason))
                self.assertEqual(guard["native"]["max_hp"], 100)
                self.assertNotIn("permanent_hp_loss", guard)
