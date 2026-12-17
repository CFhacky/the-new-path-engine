"""Spell resistance modifiers, SR on melee touch spells and temporary hit
points (abilities SR_MOD and TEMP_HP), on both engines.

An ``{op: "mod", stat: "sr", value: N}`` effect gives its holder spell
resistance N; SR does not stack, so the holder's SR is the highest of its
card's and its live modifiers'. A negative N lowers it (Spell Vulnerability,
a shattermantle weapon), never below 0. Every caster level check reads it:
an effect's ``sr``, a ray's and a melee touch spell's ``ray_cl``; so does
``inspect_resistance``.

An ``{op: "mod", stat: "temp_hp", value: N}`` effect gives its holder a pool
of temporary hit points that takes lethal damage before its hit points
(OpenTemple Temporary_Hit_Points); pools do not stack (the highest
holds, Magic Item Compendium "Mindfeeder"), and a spent pool is removed.
Damage a pool takes is still damage dealt: a caster's Concentration check
(an attack of opportunity, a readied attack, a casting under way) and an
interrupted disarm count it.

A profile's ``drain_temp_hp`` gives the attacker a pool equal to the damage
its strike dealt (to hit points and to the target's own temporary hit
points), at most the target's hit points and pool before it plus ``over``
(SRD 3.5 Vampiric Touch).

Each scene plays two D35E bestiary Owlbears through ``roster.step`` and the
kernel turn on one retained tape and compares logs and states.
"""

import copy
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "tests")]
import abilities as a, combat_log as cl, kernel_bridge as bridge, roster as r  # noqa: E402
import test_multi_second_casting as casting  # noqa: E402
import test_native_turn as nt  # noqa: E402
import test_weapon_boons as boons  # noqa: E402
from test_ability_scores import owlbear, rename, scene, taped  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import dumps  # noqa: E402

SEEDS = range(8)


def state_ids(state):
    return [x["id"] for x in state["actors"]]
MANTLE = {"time": "initial", "effects": [
    {"op": "mod", "stat": "sr", "value": 25, "group": "mantle", "until": "encounter"}]}
SALVE = {"time": "initial", "effects": [
    {"op": "mod", "stat": "sr", "value": 13, "group": "salve", "until": "encounter"}]}
BOLT = {"time": "main", "effects": [
    {"op": "energy", "kind": "fire", "value": "3d6", "target": "other", "sr": True, "cl": 5}]}
GRASP = {"time": "main", "effects": [
    {"op": "profile", "dice": "5d6", "accuracy": 6, "touch": True, "damage_kind": "electricity",
     "ray_cl": 5}]}
VIGOR = {"time": "initial", "effects": [
    {"op": "mod", "stat": "temp_hp", "value": 20, "group": "vigor", "until": "encounter"}]}
AID = {"time": "main", "effects": [
    {"op": "mod", "stat": "temp_hp", "value": "1d8+5", "group": "aid", "until": "encounter"}]}
# Spell Vulnerability's shape: the target's SR falls by 9.
VULNERABLE = {"time": "main", "effects": [
    {"op": "mod", "stat": "sr", "value": -9, "target": "other", "group": "vulnerable",
     "until": "encounter"}]}
# A shattermantle hit's shape: -2 on each use, the reductions adding up.
SHATTER = {"time": "swift", "effects": [
    {"op": "mod", "stat": "sr", "value": -2, "target": "other", "group": "shatter", "stack": True,
     "until": "encounter"}]}
# Vampiric Touch's shape at caster level 10.
DRAIN = {"time": "main", "effects": [
    {"op": "profile", "dice": "5d6", "accuracy": 16, "touch": True, "damage_kind": "negative",
     "fury": False, "ray_cl": 10, "drain_temp_hp": {"turns": 600, "group": "vampiric", "over": 10}}]}
INSPECT = {"time": "main", "effects": [{"op": "inspect_resistance", "target": "other"}]}
TEARS = {n: {"time": "main", "effects": [
    {"op": "mod", "stat": "temp_hp", "value": n, "group": "tears", "until": "encounter"}]}
    for n in (12, 24)}


class Shape(unittest.TestCase):
    def test_validation(self):
        a.validate_effect({"op": "mod", "stat": "sr", "value": 20, "until": "encounter"}, {})
        a.validate_effect({"op": "mod", "stat": "temp_hp", "value": "1d10+5", "until": "encounter"}, {})
        a.validate_effect({"op": "mod", "stat": "sr", "value": -5, "until": "encounter"}, {})
        for bad in (0, "1d4", "-1d4"):
            with self.assertRaises(ValueError):
                a.validate_effect({"op": "mod", "stat": "sr", "value": bad}, {})
        with self.assertRaises(ValueError):
            a.validate_effect({"op": "mod", "stat": "temp_hp", "value": 5, "stack": True}, {})
        # A pool is at least 1 point: dice that can roll under 1 are refused.
        for bad in (0, -3, "-1d4", "1d4-6", "1d6-1", "2d4-2"):
            with self.assertRaises(ValueError):
                a.validate_effect({"op": "mod", "stat": "temp_hp", "value": bad}, {})
        for good in (1, "1d4", "2d4-1", "1d6+0"):
            a.validate_effect({"op": "mod", "stat": "temp_hp", "value": good, "until": "encounter"}, {})
        a.validate_effect(GRASP["effects"][0], {})
        a.validate_effect(DRAIN["effects"][0], {})
        for bad in ({"turns": 600}, {"turns": 0, "group": "g"}, {"turns": 5, "group": " "},
                    {"turns": 5, "group": "g", "over": -1}, {"turns": 5, "group": "g", "half": True}, 600):
            with self.assertRaises((ValueError, KeyError, TypeError)):
                a.validate_effect(dict(DRAIN["effects"][0], drain_temp_hp=bad), {})
        with self.assertRaises(ValueError):
            a.validate_effect(dict(GRASP["effects"][0], touch=False), {})

    def test_highest_sr_applies(self):
        state = scene(0, owlbear({"Mantle": MANTLE, "Salve": SALVE}), owlbear(change=rename))
        turn = r.Turn(copy.deepcopy(state))
        self.assertEqual(turn.sr(0), 25)
        self.assertEqual(turn.sr(1), 0)
        turn.c[0]["sr"] = 30
        self.assertEqual(turn.sr(0), 30)

    def test_reductions_add_up_and_stop_at_zero(self):
        state = scene(0, owlbear({"Mantle": MANTLE}), owlbear(change=rename))
        turn = r.Turn(copy.deepcopy(state))
        lower = dict(stat="sr", until="encounter", expiry=0)
        turn.u[0]["mods"] += [dict(lower, value=-2, group="shatter"), dict(lower, value=-2, group="shatter")]
        self.assertEqual(turn.sr(0), 21)
        turn.u[0]["mods"].append(dict(lower, value=-30, group="vulnerable"))
        self.assertEqual(turn.sr(0), 0)
        # A reduction alone leaves a creature without SR at 0.
        turn.u[1]["mods"].append(dict(lower, value=-4, group="shatter"))
        self.assertEqual(turn.sr(1), 0)

    def test_pools_do_not_stack(self):
        state = scene(0, owlbear({"Vigor": VIGOR, "Aid": dict(AID, time="initial", effects=[
            dict(AID["effects"][0], value=6)])}), owlbear(change=rename))
        turn = r.Turn(copy.deepcopy(state))
        # They do not stack: 20 and 6 hold 20, and each pool loses what is taken.
        self.assertEqual(turn.absorb(0, 15), 0)
        self.assertEqual([m["value"] for m in turn.u[0]["mods"] if m["stat"] == "temp_hp"], [5])
        self.assertEqual(turn.absorb(0, 14), 9)
        self.assertFalse([m for m in turn.u[0]["mods"] if m["stat"] == "temp_hp"])
        self.assertEqual(turn.absorb(0, 4), 4)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, plans):
        a_, b, out = copy.deepcopy(state), copy.deepcopy(state), []
        with bridge.native(self.exe, "replay"):
            for plan in plans:
                if a_["winner"] is not None:
                    break
                a_, la = r.step(a_, plan)
                b, lb = bridge.turn(b, plan)
                self.assertEqual(dumps(la), dumps(lb))
                self.assertEqual(dumps(a_), dumps(b))
                out.append((a_, la))
        self.assertEqual(b["cursor"], len(state["tape"]))
        return out

    def test_sr_modifier_checked(self):
        checks = []
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{"main": "Bolt"}, {"main": "Bolt"}] * 4 + [{}] * 6
                first = owlbear({"Mantle": MANTLE, "Salve": SALVE, "Bolt": BOLT})
                second = owlbear({"Bolt": BOLT}, change=rename)
                state = taped(scene(seed, first, second), plans)
                for _, log in self.parity(state, plans):
                    checks += [e for e in log["events"] if "sr" in e and "roll" in e]
        warded = [e["sr"] for e in checks]
        self.assertIn(25, warded)
        self.assertNotIn(13, warded)

    def test_melee_touch_spell_checks_sr(self):
        seen = []
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{"main": "Grasp"}, {}] * 6
                first = owlbear({"Grasp": GRASP})
                second = owlbear({"Mantle": MANTLE}, change=rename)
                state = taped(scene(seed, first, second), plans)
                for _, log in self.parity(state, plans):
                    seen += [e for e in log["events"] if e.get("ray") is False]
        self.assertTrue(seen)
        self.assertTrue(all(e["sr"] == 25 for e in seen))
        self.assertTrue(any(e["resisted"] for e in seen))

    def test_sr_reductions(self):
        seen = []
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{"main": "Vulnerable", "swift": "Shatter"}, {}, {"main": "Bolt", "swift": "Shatter"},
                         {}, {"main": "Inspect", "swift": "pass"}, {}]
                first = owlbear({"Vulnerable": VULNERABLE, "Shatter": SHATTER, "Bolt": BOLT, "Inspect": INSPECT})
                second = owlbear({"Mantle": MANTLE}, change=rename)
                state = taped(scene(seed, first, second), plans)
                out = self.parity(state, plans)
                for _, log in out:
                    seen += [e["sr"] for e in log["events"] if "sr" in e and "roll" in e]
                    seen += [e["knowledge"]["sr"] for e in log["events"] if "knowledge" in e]
        # 25 less 9 and two hits of 2, checked by the bolt and seen by the inspection.
        self.assertEqual(set(seen), {12})

    def test_a_smaller_pool_does_not_replace_a_larger(self):
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{"main": "Tears 24"}, {"main": "pass", "swift": "pass"}, {"main": "Tears 12"},
                         {"main": "pass", "swift": "pass"}, {"main": "Tears 24"}]
                first = owlbear({f"Tears {n}": rule for n, rule in TEARS.items()})
                state = taped(scene(seed, first, owlbear(change=rename)), plans)
                pools = [[m["value"] for m in s["units"][0]["mods"] if m["stat"] == "temp_hp"]
                         for s, _ in self.parity(state, plans)]
                self.assertEqual(pools[0], [24])
                # The smaller pool overlaps the larger one; the larger still holds.
                self.assertEqual(pools[2], [24, 12])
                self.assertEqual(pools[4], [24])

    def test_absorbed_damage_still_tests_concentration(self):
        """SRD 3.5 Concentration: damage while casting, DC 10 + damage dealt +
        spell level; what a temporary hit point pool takes is damage dealt."""
        checked = 0
        for seed in range(24):
            with self.subTest(seed=seed):
                state = casting.scene(casting.d20_rule(), seed=seed, will={})
                state["units"][1]["mods"].append(
                    dict(stat="temp_hp", value=500, group="vigor", until="encounter", expiry=0))
                plans = [casting.CAST, casting.AUTO]
                state = taped(state, plans)
                (_, _), (after, log) = self.parity(state, plans)
                absorbed = sum(e["temp_hp_absorbed"] for e in log["events"] if "temp_hp_absorbed" in e)
                self.assertEqual(after["units"][1]["native"]["hp"], 900)
                held = after["units"][1].get("casting")
                if absorbed and held:
                    self.assertEqual(held["hp"], 900 + absorbed)
                if not absorbed:
                    continue
                state2, plans2 = dict(after), [casting.AUTO]
                state2 = taped({k: v for k, v in state2.items() if k not in ("tape", "cursor")}, plans2)
                (_, log2), = self.parity(state2, plans2)
                if any(e.get("reason") == "turn lost" for e in log2["events"]):
                    continue
                checks = [e for e in log2["events"] if "concentration" in e]
                self.assertEqual([e["dc"] for e in checks], [10 + absorbed + casting.D20["spell_level"]])
                checked += 1
        self.assertTrue(checked, "no seed struck the caster")

    def test_absorbed_damage_reaches_a_watched_caster(self):
        """A held weapon boon (roster Body.watch): the Concentration DC is
        10 + the whole packet + spell level whether the pool takes part of
        it or all of it."""
        os.environ.setdefault("NEW_PATH_KERNEL", str(self.exe))
        tape = [[20, 17], [6, 6], [6, 6], [6, 6], [8, 3], [20, 1]]
        for pool in (2, 10):
            with self.subTest(pool=pool):
                state = boons.WeaponBoons.fixture(self, list(tape), spell="Thunder Boon", level=2)
                state["units"][0]["mods"].append(
                    dict(stat="temp_hp", value=pool, group="vigor", until="encounter", expiry=0))
                state, _ = boons.WeaponBoons.both(self, state, boons.CAST)
                state, log = boons.WeaponBoons.both(
                    self, state, dict(main="Longsword", swift="pass", target="Caster"))
                absorbed = [e["temp_hp_absorbed"] for e in log["events"] if "temp_hp_absorbed" in e]
                self.assertEqual(absorbed, [min(pool, 4)])
                self.assertEqual(state["units"][0]["native"]["hp"], 60 - (4 - absorbed[0]))
                check = next(e for e in log["events"] if "maintained" in e)
                self.assertEqual(check["dc"], 16)

    def pooled(self, state, who, value):
        state["units"][state_ids(state).index(who)]["mods"].append(
            dict(stat="temp_hp", value=value, group="vigor", until="encounter", expiry=0))
        return state

    def test_an_attack_of_opportunity_counts_absorbed_damage(self):
        """SRD 3.5 Concentration: "DC 10 + damage dealt". Casting in a
        threatened square: the attack of opportunity's damage sets the DC
        whether hit points or temporary hit points took it."""
        compared = 0
        for seed in range(12):
            checks = {}
            for pool in (0, 3, 500):
                with self.subTest(seed=seed, pool=pool):
                    state = nt.caster_duel(seed)
                    if pool:
                        self.pooled(state, "Evoker", pool)
                    state = nt.retained(state, nt.CASTING)
                    out = self.parity(state, nt.CASTING)
                    events = [e for _, log in out[:2] for e in log["events"]]
                    absorbed = sum(e["temp_hp_absorbed"] for e in events if "temp_hp_absorbed" in e)
                    checks[pool] = [e["dc"] for e in events if "concentration" in e], absorbed
                    if pool == 500:
                        self.assertEqual(out[1][0]["units"][0]["native"]["hp"], 60)
            if not checks[0][0]:
                continue
            compared += 1
            for pool in (3, 500):
                self.assertEqual(checks[pool][0], checks[0][0], (seed, pool))
                self.assertTrue(checks[pool][1], (seed, pool))
        self.assertTrue(compared, "no seed struck the caster")

    def test_a_readied_attack_counts_absorbed_damage(self):
        """The readied longsword against a casting: the same DC with a pool."""
        compared = 0
        for seed in range(12):
            checks = {}
            for pool in (0, 500):
                with self.subTest(seed=seed, pool=pool):
                    setup = dict(cl.INTERRUPT, seed=seed)

                    def build():
                        state = cl.control_state(setup)
                        return self.pooled(state, "Evoker", pool) if pool else state

                    plans = [[nt.ready("Magic Missile")], [dict(main="Magic Missile", move=[5, 0, 0])]]
                    trace, _, _ = cl.record(build(), nt.planner(plans), setup=setup, step=cl.r.step)
                    with bridge.native(self.exe, "replay"):
                        self.assertFalse(cl.replay(trace, build(), step=bridge.turn)["diverged"])
                    events = [x["event"] for t in trace["attempts"] if t["kind"] == "turn"
                              for x in t["events"] if "event" in x]
                    self.assertTrue(any("interrupt" in e for e in events))
                    absorbed = sum(e["temp_hp_absorbed"] for e in events if "temp_hp_absorbed" in e)
                    checks[pool] = [e["dc"] for e in events if "concentration" in e], absorbed
            if not checks[0][0]:
                continue
            compared += 1
            self.assertEqual(checks[500][0], checks[0][0], seed)
            self.assertTrue(checks[500][1], seed)
        self.assertTrue(compared, "no seed struck the caster")

    def test_a_disarm_attempt_reads_absorbed_damage(self):
        """SRD 3.5 Disarm: "If the defender's attack of opportunity deals any
        damage, your disarm attempt fails." roster.Turn.disarm reads
        provoke_threats, which counts what a pool took."""
        struck = 0
        for seed in range(12):
            taken = {}
            for pool in (0, 500):
                state, _ = r.step(nt.caster_duel(seed), nt.CASTING[0])
                if pool:
                    self.pooled(state, "Evoker", pool)
                turn = r.Turn(copy.deepcopy(state))
                with a.f.using_dice(turn.die), a.skill_check.using_dice(turn.die):
                    taken[pool] = turn.provoke_threats(0, turn.people[0]["position"], set(), "disarm foe",
                                                       candidates={1})
                if pool:
                    self.assertEqual(turn.d[0].hp, 60)
            self.assertEqual(taken[500], taken[0], seed)
            struck += bool(taken[0])
        self.assertTrue(struck, "no seed struck")

    def test_drain_counts_what_the_targets_pool_took(self):
        """SRD 3.5 Vampiric Touch: temporary hit points "equal to the damage
        you deal", at most "the subject's current hit points +10": damage the
        target's own temporary hit points took is dealt, and those points are
        part of its current hit points."""
        partly = wholly = capped = 0
        for seed in SEEDS:
            for left, pool in ((None, 12), (None, 500), (3, 2)):
                with self.subTest(seed=seed, left=left, pool=pool):
                    plans = [{"main": "Drain"}, {}] * 3
                    state = scene(seed, owlbear({"Drain": DRAIN}), owlbear(change=rename))
                    if left:
                        state["units"][1]["native"]["hp"] = left
                    state["units"][1]["mods"].append(
                        dict(stat="temp_hp", value=pool, group="vigor", until="encounter", expiry=0))
                    state = taped(state, plans)
                    before, held = state["units"][1]["native"]["hp"], pool
                    for after, log in self.parity(state, plans):
                        hp = after["units"][1]["native"]["hp"]
                        if log["actor"] == 0:
                            absorbed = sum(e["temp_hp_absorbed"] for e in log["events"]
                                           if e.get("actor") == 1 and "temp_hp_absorbed" in e)
                            gained = [e["value"] for e in log["events"]
                                      if e.get("effect") == "mod" and e.get("actor") == 0 and e.get("target") == 0]
                            dealt = before - hp + absorbed
                            self.assertEqual(gained, [min(dealt, before + held + 10)] if dealt else [])
                            partly += bool(absorbed and before > hp)
                            wholly += bool(absorbed and before == hp)
                            capped += dealt > before + held + 10
                            held -= absorbed
                        before = hp
        self.assertTrue(partly and wholly and capped, (partly, wholly, capped))

    def test_drain_gives_the_hit_points_taken(self):
        gains = capped = 0
        for seed in SEEDS:
            for left in (None, 3):
                with self.subTest(seed=seed, left=left):
                    plans = [{"main": "Drain"}, {}] * 4
                    state = scene(seed, owlbear({"Drain": DRAIN}), owlbear(change=rename))
                    if left:
                        state["units"][1]["native"]["hp"] = left
                    state = taped(state, plans)
                    before = state["units"][1]["native"]["hp"]
                    for after, log in self.parity(state, plans):
                        hp = after["units"][1]["native"]["hp"]
                        gained = [e["value"] for e in log["events"]
                                  if e.get("effect") == "mod" and e.get("actor") == 0 and e.get("target") == 0]
                        if log["actor"] == 0 and before > hp:
                            self.assertEqual(gained, [min(before - hp, before + 10)])
                            self.assertIn(gained[0], [m["value"] for m in after["units"][0]["mods"]
                                                      if m["stat"] == "temp_hp"])
                            gains += 1
                            capped += before - hp > before + 10
                        elif log["actor"] == 0:
                            self.assertEqual(gained, [])
                        before = hp
        self.assertTrue(gains and capped)

    def test_a_pool_never_adds_damage(self):
        """A pool below 1 cannot be written (test_native_start_sustain holds
        the kernel's validator to the reference's); one forced into a state
        takes nothing and adds nothing to a packet."""
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{"main": "Bolt"}]
                state = scene(seed, owlbear({"Bolt": BOLT}), owlbear(change=rename))
                bare = taped(copy.deepcopy(state), plans)
                state["units"][1]["mods"].append(
                    dict(stat="temp_hp", value=-5, group="vigor", until="encounter", expiry=0))
                state = taped(state, plans)
                (plain, _), (forced, log) = self.parity(bare, plans)[0], self.parity(state, plans)[0]
                self.assertLess(plain["units"][1]["native"]["hp"], 52)
                self.assertEqual(forced["units"][1]["native"]["hp"], plain["units"][1]["native"]["hp"])
                self.assertFalse([e for e in log["events"] if "temp_hp_absorbed" in e])

    def test_kernel_refuses_bad_shapes(self):
        state = scene(0, owlbear({"Drain": DRAIN}), owlbear(change=rename))
        for bad in ({"turns": 600}, {"turns": 0, "group": "g"}, {"turns": 5, "group": "g", "over": -1},
                    {"turns": 5, "group": "g", "half": True}):
            broken = copy.deepcopy(state)
            broken["sheets"][0]["rules"]["Drain"]["effects"][0]["drain_temp_hp"] = bad
            with bridge.native(self.exe), self.assertRaises(bridge.Unsupported):
                bridge.turn(dict(broken, tape=[], cursor=0), {"main": "Drain"})

    def test_temporary_hit_points_absorb(self):
        absorbed = []
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{"main": "Aid"}] + [{}] * 30
                first = owlbear({"Vigor": VIGOR, "Aid": AID})
                state = taped(scene(seed, first, owlbear(change=rename)), plans)
                for _, log in self.parity(state, plans):
                    absorbed += [e["temp_hp_absorbed"] for e in log["events"] if "temp_hp_absorbed" in e]
        self.assertTrue(absorbed)
        # The higher of 20 and 1d8+5 at most per packet.
        self.assertLessEqual(max(absorbed), 20)


if __name__ == "__main__":
    unittest.main()
