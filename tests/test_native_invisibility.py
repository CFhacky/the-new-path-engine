"""Invisibility and the senses that find an unseen creature, on the kernel turn.

The scene actor keys ``invisible``, ``perceived`` and ``sight``, the
invisibility spell's modifiers (stat ``invisible``, groups ``invisibility``
and ``invisibility, greater``), ``preserve_concealment`` with a real
invisible actor, and every sense against an unseen creature: blindsight,
blindsense, tremorsense (activity records), scent (presence, a noted
direction, the 5 ft pinpoint), unpublished senses (presence, direction,
location, sight; with and without line of effect), free Listen checks
against Move Silently with distance and obstacles, heard bearings and fixes.
Creatures go unseen by invisibility and by darkness or fog zones.

Each scene runs on ``roster.step`` and on the kernel turn, over many seeds,
with the reference's dice retained (and, separately, rolled from the seeded
generator with no tape); logs, dice, states and cursor must be identical
(compared with sorted keys), and every declaration the reference refuses is
refused the same way and spends nothing. The ratchet grid's invisible scenes
(tests/test_native_ratchet.py on the ratchet branch: sensing:invisible,
sensing:senses and campaign:retsu-fresh) are rebuilt here and replay clean
through ``combat_log.record`` / ``combat_log.replay``.

Faerie Fire is ported on another branch; only the outlining read that
invisibility needs (a ``faerie fire`` modifier group) is exercised here.
"""

import copy
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "examples" / "roster"),
                str(ROOT / "examples" / "characters")]
import combat_log as cl, kernel_bridge as bridge, roster as r  # noqa: E402
import test_sensing as SN  # noqa: E402
from test_characters import card  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import dumps, refusal  # noqa: E402

E, H, RAT = SN.EVOKER, SN.HOB, SN.RAT
SEEDS = range(10)
ATTACK_HOB = [{"main": "Magic Missile", "target": "Hob"}, {"main": "Quarterstaff", "target": "Hob"},
              {"main": "Ray of Frost", "target": "Hob"}, {}]
DARK = dict(min=[-100, -100, -10], max=[100, 100, 20], tags=["dark"])
FOG = dict(min=[9, -10, -1], max=[11, 10, 10], tags=["fog"])
WALL = dict(min=[9, -10, -1], max=[11, 10, 10], tags=["solid", "stone wall"])
DOOR = dict(min=[20, -5, 0], max=[21, 5, 10], tags=["door"])
FAERIE = dict(stat="ac", value=0, group="faerie fire", until="end", expiry=99)


def mod(stat, group, value=1, until="start", expiry=99):
    return dict(stat=stat, value=value, group=group, until=until, expiry=expiry)


def duel(seed, evoker=None, hob=None, zones=None, hearing=True, sheets=(E, H), hob_at=(40, 0, 0)):
    """The evoker at the origin, the hobgoblin (acting first) at ``hob_at``."""
    actors = [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30, **(evoker or {})),
              dict(id="Hob", team="b", position=list(hob_at), speed=30, **(hob or {}))]
    return SN.scene(seed, actors, list(sheets), [1, 0], zones, hearing)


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
class Invisibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def lockstep(self, state, turns, limit=None, tape=True):
        """Run both resolvers turn by turn (``turns[t]`` lists alternatives).
        With ``tape`` the reference's dice are retained first; without, both
        roll the seeded generator."""
        count = limit or len(turns)
        # The default declaration closes every list (a blocked move or an
        # unseen target leaves the turn to the policy).
        alternatives = lambda t: (turns[t] if t < len(turns) else []) + [{}]  # noqa: E731
        if tape:
            sim, dice = copy.deepcopy(state), []
            for t in range(count):
                if sim["winner"] is not None:
                    break
                _, _, (sim, log) = choose(r.step, sim, alternatives(t))
                dice += log["dice"]
            state = copy.deepcopy(state)
            state["tape"], state["cursor"] = [list(f) for f in dice], 0
        a, b, logs = copy.deepcopy(state), copy.deepcopy(state), []
        with bridge.native(self.exe, "replay" if tape else "simulation"):
            for t in range(count):
                if a["winner"] is not None:
                    break
                refused, plan, (a, la) = choose(r.step, a, alternatives(t))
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
        if tape:
            self.assertEqual(b["cursor"], len(state["tape"]))
        return logs, b

    def both(self, build, turns, limit=None, seeds=SEEDS):
        """lockstep over seeds, retained and seeded; every event of every run."""
        events = []
        for seed in seeds:
            for tape in (True, False):
                with self.subTest(seed=seed, tape=tape):
                    logs, final = self.lockstep(build(seed), turns, limit, tape)
                    events += [e for _, log in logs for e in log["events"]]
        return events

    # ------------------------------------------------------------ the grid

    def grid(self):
        """The ratchet grid's invisible scenes (sensing and campaign builders)."""
        import retsu_fresh

        out = []
        for hearing in (True, False):
            out.append((f"hearing={hearing}", lambda hearing=hearing: SN.scene(
                0, [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30),
                    dict(id="Hob", team="b", position=[40, 0, 0], speed=30, invisible=True)],
                [E, H], [1, 0], None, hearing),
                [[dict(move=[30, 0, 0], main="pass")], [{}], [{}], [{"main": "Quarterstaff", "target": "Hob"}, {}]]
                + [[{}]] * 4))
        for sense in ("blindsense", "blindsight", "tremorsense", "scent"):
            out.append((sense, lambda sense=sense: SN.scene(
                0, [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30, senses={sense: dict(range=30)}),
                    dict(id="Hob", team="b", position=[20, 0, 0], speed=30, invisible=True)],
                [E, H], [1, 0], None, False),
                [[dict(move=[15, 0, 0], main="pass")], [{"main": "Magic Missile", "target": "Hob"}, {}]]
                + [[{}]] * 4))

        def unseen():
            s = r.start([E, H], [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30),
                                 dict(id="Hob", team="b", position=[5, 0, 0], speed=30, invisible=True)],
                        0, scoped=True)
            s["order"] = [1, 0]
            for u in s["units"]:
                u["native"]["hp"] = 60
            return s
        out.append(("unseen-adjacent", unseen, [[{}]] * 6))

        def retsu():
            return SN.scene(1, [dict(id="Retsu", team="a", position=[0, 0, 0], speed=30,
                                     senses=retsu_fresh.spiritual_sense()),
                                dict(id="Hob", team="b", position=[40, 0, 0], speed=30, invisible=True)],
                            [E, H], [1, 0], hearing=False)
        out.append(("spiritual-sense", retsu, [[dict(main="pass")]] * 4))
        return out

    def fixed(self, plans):
        def choose_(state, history):
            done = sum(1 for e in history if e["kind"] == "turn")
            return list(plans[done]) if done < len(plans) else None
        return choose_

    def test_ratchet_grid_scenes_replay_clean(self):
        with bridge.native(self.exe, "replay"):
            for name, build, plans in self.grid():
                with self.subTest(scene=name):
                    trace, _, _ = cl.record(build(), self.fixed(plans), setup=dict(scene=name), step=r.step)
                    check = cl.replay(trace, build(), step=bridge.turn)
                    self.assertFalse(check["diverged"], check["diverged"])

    def test_ratchet_grid_scenes_over_seeds(self):
        for name, build, plans in self.grid():
            def seeded(seed, build=build):
                s = build()
                s["seed"] = seed
                return s
            with self.subTest(scene=name):
                self.both(seeded, plans, limit=len(plans) + 2, seeds=range(6))

    # ------------------------------------------------------------ hearing

    def test_listen_rows_distance_and_obstacles(self):
        cases = {
            "half": (dict(move=[30, 0, 0], main="pass"), None, {}),
            "full": (dict(move=[10, 0, 0], main="pass"), None, {}),
            "still": (dict(main="pass"), None, {}),
            "silent": (dict(move=[30, 0, 0], main="pass"), None, dict(audible=False)),
            "door": (dict(move=[30, 0, 0], main="pass"), [DOOR], {}),
            "wall": (dict(move=[30, 0, 0], main="pass"), [dict(WALL, min=[19, -10, -1], max=[21, 10, 10])], {}),
            "float": (dict(move=[30.5, 0.25, 0], main="pass"), None, {}),
        }
        rows = set()
        for name, (first, zones, extra) in cases.items():
            build = lambda seed, zones=zones, extra=extra: duel(  # noqa: E731
                seed, hob=dict(invisible=True, **extra), zones=zones)
            with self.subTest(case=name):
                events = self.both(build, [[first], [{}], [first], ATTACK_HOB, [{}]], limit=8)
            listens = [e for e in events if "listen" in e]
            rows |= {e.get("row") for e in listens}
            if name in ("still", "silent"):
                self.assertEqual(listens, [])
            if name in ("door", "wall"):
                self.assertTrue(any(e.get("obstacles") for e in listens))
        self.assertTrue({"moving at half speed", "moving at full speed"} <= rows)

    def test_combat_noise_pinpoints_and_fixes_expire(self):
        def build(seed):
            return SN.scene(seed, [
                dict(id="Evoker", team="a", position=[0, 0, 0], speed=30),
                dict(id="Hob", team="b", position=[5, 0, 0], speed=30, invisible=True),
                dict(id="Rat", team="a", position=[30, 0, 0], speed=40),
            ], [E, H, RAT], [1, 2, 0])
        turns = [[dict(main="Longsword", target="Evoker")], [dict(main="pass")], [{}],
                 [dict(move=[5, 10, 0], main="pass")], [dict(main="Bite", target="Hob"), {}], ATTACK_HOB]
        events = self.both(build, turns, limit=10, seeds=range(16))
        results = {e["result"] for e in events if "listen" in e}
        self.assertTrue({"pinpointed", "detected"} <= results, results)

    def test_missing_skills_are_unresolved(self):
        mute = SN.sheet("evoker", skills=None)
        sneaky = SN.sheet("hobgoblin-warrior", skills={"Listen": 2})
        for sheets, missing in (((mute, H), "Listen"), ((E, sneaky), "Move Silently")):
            with self.subTest(missing=missing):
                events = self.both(lambda seed: duel(seed, hob=dict(invisible=True), sheets=sheets),
                                   [[dict(move=[30, 0, 0], main="pass")], [{}]], seeds=range(3))
                self.assertIn(missing, {e.get("missing") for e in events if "listen" in e})

    def test_skill_names_are_matched_stripped_and_casefolded(self):
        odd = SN.sheet("evoker", skills={" LISTEN ": 6, "Move Silently": 2})
        twice = SN.sheet("evoker", skills={"Listen": 6, "listen": 1})
        events = self.both(lambda seed: duel(seed, hob=dict(invisible=True), sheets=(odd, H)),
                           [[dict(move=[30, 0, 0], main="pass")], [{}]], seeds=range(3))
        self.assertEqual({e["bonus"] for e in events if "listen" in e}, {6})
        # The reference refuses an ambiguous total; so does the kernel.
        state, _ = r.step(duel(0, hob=dict(invisible=True), sheets=(twice, H)), dict(move=[30, 0, 0], main="pass"))
        with bridge.native(self.exe, "replay"):
            self.assertEqual(refusal(r.step, state, {}), refusal(bridge.turn, state, {}))
            self.assertEqual(refusal(bridge.turn, state, {})[0], "ambiguous Listen totals")

    # ------------------------------------------------------------ senses

    def test_each_sense_against_an_invisible_creature(self):
        senses = {
            "blindsense": dict(blindsense=dict(range=30)),
            "blindsight": dict(blindsight=dict(range=30)),
            "tremorsense": dict(tremorsense=dict(range=30)),
            "scent": dict(scent=dict(range=30, source="test receipt")),
            "presence": dict(echo=dict(range=30, source="test receipt", determines="presence")),
            "direction": dict(echo=dict(range=30, source="test receipt", determines="direction")),
            "location": dict(echo=dict(range=30, source="test receipt", determines="location")),
            "sight": dict(echo=dict(range=30, source="test receipt", determines="sight")),
        }
        turns = [[dict(move=[15, 0, 0], main="pass")], ATTACK_HOB, [{}], [dict(move=[5, 0, 0], main="pass")],
                 [dict(note_scent=True, main="pass"), {}], ATTACK_HOB]
        for name, sense in senses.items():
            with self.subTest(sense=name):
                self.both(lambda seed, sense=sense: duel(seed, evoker=dict(senses=sense), hob=dict(invisible=True),
                                                         hob_at=(20, 0, 0)), turns, limit=10, seeds=range(6))

    def test_senses_in_darkness_and_fog(self):
        senses = [dict(blindsense=dict(range=40)), dict(blindsight=dict(range=40)), dict(tremorsense=dict(range=40)),
                  dict(scent=dict(range=40)),
                  dict(echo=dict(range=40, source="test receipt", determines="direction", line_of_effect=True)),
                  dict(echo=dict(range=40, source="test receipt", determines="sight", line_of_effect=True)),
                  dict(echo=dict(range=40, source="test receipt", determines="location"))]
        turns = [[dict(move=[15, 0, 0], main="pass")], ATTACK_HOB, [dict(move=[10, 0, 0], main="pass")], ATTACK_HOB,
                 [{}], ATTACK_HOB]
        for zones in ([DARK], [FOG], [WALL]):
            for sense in senses:
                with self.subTest(zone=zones[0]["tags"], sense=list(sense.values())[0]):
                    self.both(lambda seed, sense=sense, zones=zones: duel(
                        seed, evoker=dict(senses=sense), zones=zones, hob_at=(25, 0, 0)),
                        turns, limit=10, seeds=range(4))

    def test_tremorsense_needs_the_ground(self):
        build = lambda seed: duel(seed, evoker=dict(senses=dict(tremorsense=dict(range=30))),  # noqa: E731
                                  hob=dict(invisible=True, fly=30), hob_at=(20, 0, 10))
        self.both(build, [[dict(move=[15, 0, 10], main="pass")], ATTACK_HOB, [dict(move=[15, 0, 0], main="pass")],
                          ATTACK_HOB], limit=6, seeds=range(4))

    def test_several_senses_keep_the_reference_order(self):
        # The rat's card scent comes first, then the scene's direction senses
        # in the actor's order: the sensed event names the first, the heard
        # bearing keeps the last.
        rat = dict(senses=dict(zeta=dict(range=40, source="z", determines="direction"),
                               alpha=dict(range=40, source="a", determines="presence"),
                               echo=dict(range=40, source="e", determines="direction")))

        def build(seed):
            return SN.scene(seed, [dict(id="Rat", team="a", position=[0, 0, 0], speed=40, **rat),
                                   dict(id="Hob", team="b", position=[20, 0, 0], speed=30, invisible=True)],
                            [RAT, H], [1, 0], hearing=True)
        events = self.both(build, [[dict(move=[10, 5, 0], main="pass")], [dict(note_scent=True, main="pass")],
                                   [dict(main="pass")], [{}]], limit=6, seeds=range(4))
        self.assertIn("scent", {e.get("sense") for e in events if "sensed" in e})
        self.assertEqual(bridge._key_order(build(0))["senses"], [["scent", "zeta", "alpha", "echo"], []])

    def test_several_senses_keep_their_order_unordered(self):
        # bridge.turn(ordered=False) hands back the kernel's sorted maps; the
        # actor's senses order is data (roster.Turn.notice walks it), so the
        # bridge keeps the caller's order and the next turn sends it again.
        rat = dict(senses=dict(zeta=dict(range=40, source="z", determines="direction"),
                               alpha=dict(range=40, source="a", determines="presence"),
                               echo=dict(range=40, source="e", determines="direction")))
        plans = [dict(move=[10, 5, 0], main="pass"), dict(main="pass"), dict(main="pass"), dict(main="pass"),
                 dict(main="pass"), dict(main="pass")]
        for hearing in (False, True):
            for seed in range(4):
                a = SN.scene(seed, [dict(id="Rat", team="a", position=[0, 0, 0], speed=40, **copy.deepcopy(rat)),
                                    dict(id="Hob", team="b", position=[20, 0, 0], speed=30, invisible=True)],
                             [RAT, H], [1, 0], hearing=hearing)
                b = copy.deepcopy(a)
                with self.subTest(hearing=hearing, seed=seed), bridge.native(self.exe, "simulation"):
                    for t, plan in enumerate(plans):
                        if a["winner"] is not None:
                            break
                        a, la = r.step(a, dict(plan))
                        b, lb = bridge.turn(b, dict(plan), shared_sheets=True, ordered=False)
                        self.assertEqual(dumps(la), dumps(lb), t)
                        self.assertEqual(dumps(a), dumps(b), t)
                        self.assertEqual(list(b["actors"][0]["senses"]), ["zeta", "alpha", "echo"])

    # ------------------------------------------------------------ sight

    def test_sight_limits_perceived_lists_true_sight_and_outlining(self):
        cases = {
            "sight": (dict(sight=10), {}, None),
            "perceived": (dict(perceived=[]), {}, None),
            "perceived-self": (dict(perceived=["Evoker"]), {}, None),
            "true-sight": (dict(true_sight=30), dict(invisible=True), None),
            "true-sight-short": (dict(true_sight=10), dict(invisible=True), None),
            "darkvision": (dict(darkvision=30), {}, [DARK]),
            "outlined": ({}, dict(invisible=True), FAERIE),
            "invisible-falsy": ({}, dict(invisible=0), None),
        }
        turns = [[dict(move=[5, 0, 0], main="pass")], ATTACK_HOB, [{}], ATTACK_HOB]
        for name, (evoker, hob, extra) in cases.items():
            def build(seed, evoker=evoker, hob=hob, extra=extra):
                zones = extra if isinstance(extra, list) else None
                s = duel(seed, evoker=evoker, hob=hob, zones=zones, hob_at=(20, 0, 0))
                if isinstance(extra, dict):
                    s["units"][1]["mods"].append(dict(extra))
                return s
            with self.subTest(case=name):
                self.both(build, turns, limit=6, seeds=range(4))

    # ------------------------------------------------------------ the spell

    def test_invisibility_modifiers(self):
        # Ordinary invisibility ends with an attack; greater persists; both
        # expire at their recorded turn.
        for group in ("invisibility", "invisibility, greater"):
            def build(seed, group=group):
                s = duel(seed, hob_at=(5, 0, 0))
                s["units"][1]["mods"].append(mod("invisible", group, expiry=s["units"][1]["turns"] + 3))
                return s
            with self.subTest(group=group):
                events = self.both(build, [[{}], ATTACK_HOB, [{}], ATTACK_HOB, [{}], ATTACK_HOB], limit=8)
                ended = [e for e in events if e.get("expired") == "invisibility"]
                self.assertEqual(bool(ended), group == "invisibility")

    def caster(self, spell):
        return card("Caster", hp=200, pools={"slot": {"max": 3}}, abilities={
            "Strike": dict(time="main", effects=[dict(op="profile", accuracy=8, dice="1d6")]),
            "Vanish": dict(transcription=spell, params=dict(level=3, cost={"slot": 1})),
        })

    def test_casting_invisibility(self):
        for spell in ("Invisibility", "Invisibility, Greater"):
            caster = self.caster(spell)

            def build(seed, caster=caster):
                s = r.start([caster, card("Target", hp=200)],
                            [dict(id="Caster", team="a", position=[0, 0, 0], speed=30, standard=["Strike", "Vanish"]),
                             dict(id="Target", team="b", position=[5, 0, 0], speed=30)], seed, scoped=True)
                s["order"] = [0, 1]
                s["hearing"] = True
                return s
            turns = [[dict(main="Vanish")], [{}], [dict(main="Strike")], [{}], [{}], [{}]]
            with self.subTest(spell=spell):
                events = self.both(build, turns, limit=8, seeds=range(6))
                self.assertTrue(any(e.get("ability") == "Vanish" for e in events))

    def test_preserve_concealment_with_real_invisibility(self):
        caster = self.caster("Invisibility")

        def build(seed):
            s = r.start([caster, card("Target", hp=200)],
                        [dict(id="Caster", team="a", position=[0, 0, 0], speed=30),
                         dict(id="Target", team="b", position=[5, 0, 0], speed=30)], seed, scoped=True)
            s["order"] = [0, 1]
            s["preserve_concealment"] = ["Caster"]
            return s
        # Automatic actions keep the concealment; an explicit order ends it.
        turns = [[dict(main="Vanish")], [{}], [{}], [{}], [dict(main="Strike")], [{}], [{}]]
        events = self.both(build, turns, limit=8, seeds=range(6))
        self.assertTrue(any(e.get("expired") == "invisibility" and e.get("reason") in ("Strike", "attack")
                            for e in events))

    # ------------------------------------------------------------ refusals

    def test_unsupported_shapes_are_named(self):
        base = duel(0, hob=dict(invisible=True))

        def actor(k, **kw):
            s = copy.deepcopy(base)
            s["actors"][k].update(kw)
            return s
        cases = [
            (actor(0, perceived=["Nobody"]), "actor perceived identities"),
            (actor(0, perceived="Hob"), "actor perceived identities"),
            (actor(0, sight=-1), "actor record"),
            (actor(0, sight=2.5), "actor record"),
            (dict(base, heard=[]), "heard record"),
            (dict(base, heard={"Evoker": []}), "heard record"),
            (dict(base, activity={"Hob": {"feet": 5}}), "activity record"),
            (dict(base, activity={"Hob": {"index": 0, "loud": True}}), "activity record"),
            (dict(base, activity={"Hob": {"index": 0, "combat": 1}}), "activity record"),
        ]
        with bridge.native(self.exe, "replay"):
            for s, why in cases:
                with self.subTest(why=why), self.assertRaises(bridge.Unsupported) as caught:
                    bridge.turn(copy.deepcopy(s), {})
                self.assertEqual(str(caught.exception), why)

    def test_listen_needs_a_skills_mapping(self):
        state, _ = r.step(duel(0, hob=dict(invisible=True)), dict(move=[30, 0, 0], main="pass"))
        state["sheets"][0]["card"]["skills"] = [["Listen", 0]]
        with bridge.native(self.exe, "replay"), self.assertRaises(bridge.Unsupported) as caught:
            bridge.turn(state, {})
        self.assertEqual(str(caught.exception), "card skills")

    def test_several_senses_need_their_order(self):
        # roster walks a creature's senses in insertion order, which the
        # kernel's sorted maps lose: without key_order "senses" it refuses.
        state = duel(0, evoker=dict(senses=dict(scent=dict(range=30), blindsense=dict(range=30))))
        with bridge.native(self.exe, "replay"), mock.patch.object(bridge, "_key_order", lambda s: None), \
                self.assertRaises(bridge.Unsupported) as caught:
            bridge.turn(state, {})
        self.assertEqual(str(caught.exception), "sense order")
        one = duel(0, evoker=dict(senses=dict(scent=dict(range=30))))
        with bridge.native(self.exe, "replay"), mock.patch.object(bridge, "_key_order", lambda s: None):
            bridge.turn(one, {})
        # A named order must name exactly the creature's senses.
        bad = dict(senses=[["scent"], []])
        with bridge.native(self.exe, "replay"), mock.patch.object(bridge, "_key_order", lambda s: bad), \
                self.assertRaises(bridge.Unsupported) as caught:
            bridge.turn(copy.deepcopy(state), {})
        self.assertEqual(str(caught.exception), "key order")


if __name__ == "__main__":
    unittest.main()
