"""Field abilities (actor ``fields``) and Faerie Fire on the kernel turn.

roster.Turn.begin_effects lays a field's zone (Darkness, Silence, Dancing
Lights: scripts/field_spells.py) on its caster, or on its target, from this
round for the field's rounds; Faerie Fire is the ``faerie fire`` modifier
group that outlines its target (roster.Turn.outlined). Each scene runs on
``roster.step`` and on the kernel turn with the reference's dice retained;
logs and states must be identical, key order included. Shapes the kernel
does not resolve raise ``Unsupported`` with a named reason.
"""

import collections
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "tests")]
import characters, combat_log as cl, field_spells, kernel_bridge as bridge, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_pit import prefix  # noqa: E402
from test_native_turn import dumps, refusal, turns, with_tape  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
SEEDS = range(12)


def scene(seed, spells=(), fields=None, zones=None, hob=None, evoker=None, rules=None, optics=None):
    """The evoker five feet from a hobgoblin (combat_log.opportunity_state),
    with SRD field spells compiled onto the evoker's sheet."""
    sheets = [characters.compile_files([CONTROLS / f"{n}.json"]) for n in ("evoker", "hobgoblin-warrior")]
    if optics:
        import fight
        fight.graft(sheets[1], optics)
    compiled = {}
    for name, params in spells:
        rule, field, _ = field_spells.compile_spell(name, **params)
        sheets[0]["rules"][name] = rule
        sheets[0]["card"]["policy"].append(name)
        if field:
            compiled[name] = field
    compiled.update(fields or {})
    for name, rule in (rules or {}).items():
        sheets[0]["rules"][name] = rule
        sheets[0]["card"]["policy"].append(name)
    people = [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30, **(evoker or {})),
              dict(id="Hob", team="b", position=[5, 0, 0], speed=30, standard=["Longsword"],
                   opportunity="auto", **(hob or {}))]
    if compiled:
        people[0]["fields"] = compiled
    state = r.start(sheets, people, seed, scoped=True)
    state["order"] = [0, 1]
    for u in state["units"]:
        u["native"]["hp"] = 60
    if zones is not None:
        state["zones"] = copy.deepcopy(zones)
    return state


DARKNESS = ("Darkness", dict(level=1, rounds=2))
SILENCE = ("Silence", dict(level=3))
LIGHTS = ("Dancing Lights", dict(level=1))
FAERIE = ("Faerie Fire", dict(level=1))
EVERYWHERE = [-50, -50, -5], [50, 50, 5]


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelFields(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, plans):
        state = with_tape(state, plans)
        reference = turns(r.step, copy.deepcopy(state), plans)
        with bridge.native(self.exe, "replay"):
            native = turns(bridge.turn, copy.deepcopy(state), plans)
        self.assertEqual(len(reference), len(native))
        for (a, la), (b, lb) in zip(reference, native):
            self.assertEqual(dumps(la), dumps(lb))
            self.assertEqual(dumps(a), dumps(b))
            # Key order too: the bridge restores roster's insertion order.
            self.assertEqual(json.dumps(a), json.dumps(b))
        self.assertEqual(native[-1][0]["cursor"], len(state["tape"]))
        return reference

    def refused(self, state, plan, reason):
        state = with_tape(state, [])
        expected = refusal(r.step, copy.deepcopy(state), plan)
        with bridge.native(self.exe, "replay"):
            actual = refusal(bridge.turn, copy.deepcopy(state), plan)
        self.assertEqual(actual, expected, plan)
        self.assertEqual(expected, (reason, True), plan)

    def events(self, logs):
        return [e for _, log in logs for e in log["events"]]

    def test_darkness_expires(self):
        """Darkness for two rounds: the hobgoblin, without darkvision, loses
        sight of the evoker inside it, then fights on once it ends."""
        struck = collections.Counter()
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, [DARKNESS]), [{"main": "Darkness"}] + [{}] * 7)
                created = [e["created"] for e in self.events(logs) if "created" in e]
                self.assertEqual(created, [dict(min=[-20, -20, -20], max=[20, 20, 20],
                                                tags=["dark", "shadowy"],
                                                start=1, end=2, radius=20)])
                self.assertEqual(list(logs[0][0]["zones"][0]), ["min", "max", "tags", "start", "end", "radius"])
                for state, log in logs:
                    if log["actor"] == 1:
                        struck[log["round"] > 2] += any("target_id" in e for e in log["events"])
        self.assertEqual(struck[False], 0)
        self.assertGreater(struck[True], 0)

    def test_cast_darkness_blocks_the_source_qualified_photo_visor(self):
        state = scene(0, [DARKNESS], optics="tr-photo-visors-contacts-common")
        logs = self.parity(state, [{"main": "Darkness"}, {}])
        created = next(e["created"] for e in self.events(logs) if "created" in e)
        self.assertIn("magical_darkness", created["tags"])
        self.assertFalse(any("target_id" in e for e in logs[1][1]["events"]))

    def test_darkvision_sees_through_darkness(self):
        struck = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, [DARKNESS], hob=dict(darkvision=60)), [{"main": "Darkness"}] + [{}] * 3)
                struck += any("target_id" in e for state, log in logs if log["actor"] == 1 for e in log["events"])
        self.assertGreater(struck, 0)

    def test_true_sight_sees_through_darkness(self):
        """terrain.visible: true sight within range pierces a Darkness field
        laid mid-turn, with no darkvision to help."""
        struck = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, [DARKNESS], hob=dict(true_sight=60, darkvision=0)),
                                   [{"main": "Darkness"}] + [{}] * 3)
                struck += any("target_id" in e for state, log in logs if log["actor"] == 1 and log["round"] <= 2
                              for e in log["events"])
        self.assertGreater(struck, 0)

    def test_true_sight_sees_through_existing_darkness(self):
        """The same rule for a dark zone present at load."""
        zones = [dict(min=EVERYWHERE[0], max=EVERYWHERE[1], tags=["dark"])]
        struck = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, zones=zones, hob=dict(true_sight=60, darkvision=0)), [{}] * 4)
                struck += any("target_id" in e for state, log in logs if log["actor"] == 1 for e in log["events"])
        self.assertGreater(struck, 0)

    def test_silence_suppresses_verbal_components(self):
        state, _ = r.step(scene(0, [SILENCE]), {"main": "Silence"})
        state, _ = r.step(state, {"main": "pass"})
        self.assertEqual(state["zones"][0]["tags"], ["silent"])
        self.assertEqual(state["zones"][0]["end"], 30)
        self.refused(state, {"main": "Magic Missile", "target": "Hob"},
                     "illegal main action Magic Missile (verbal component suppressed)")
        for seed in SEEDS:
            with self.subTest(seed=seed):
                self.parity(scene(seed, [SILENCE]), [{"main": "Silence"}, {"main": "pass"},
                                                     {"main": "Quarterstaff", "target": "Hob"}, {}])

    def test_dancing_lights_light_a_dark_scene(self):
        """In magical darkness neither side sees; under Dancing Lights both
        squares are lit and the hobgoblin finds its foe."""
        dark = [dict(min=EVERYWHERE[0], max=EVERYWHERE[1], tags=["dark"])]
        struck = collections.Counter()
        for seed in SEEDS:
            for lit in (False, True):
                plans = [{"main": "Dancing Lights"} if lit else {"main": "pass"}] + [{}] * 3
                with self.subTest(seed=seed, lit=lit):
                    logs = self.parity(scene(seed, [LIGHTS], zones=dark), plans)
                    struck[lit] += any("target_id" in e for state, log in logs if log["actor"] == 1
                                       for e in log["events"])
                    if lit:
                        self.assertEqual(logs[0][0]["zones"][-1]["tags"], ["light"])
                        self.assertEqual(logs[0][0]["zones"][-1]["end"], 10)
        self.assertEqual(struck[False], 0)
        self.assertGreater(struck[True], 0)

    def test_faerie_fire_outlines_in_shadow(self):
        shadow = [dict(min=EVERYWHERE[0], max=EVERYWHERE[1], tags=["shadowy"])]
        seen = collections.Counter()
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{"main": "Faerie Fire", "target": "Hob"}] + [{}, {"main": "Quarterstaff", "target": "Hob"}] * 4
                logs = self.parity(scene(seed, [FAERIE], zones=shadow), plans)
                mods = logs[0][0]["units"][1]["mods"]
                self.assertEqual([m["group"] for m in mods], ["faerie fire"])
                for e in self.events(logs):
                    if "concealment" in e:
                        seen[e["actor"]] += 1
                        self.assertEqual(e["concealment"], 20)
        # The outlined hobgoblin is never concealed; the evoker still is.
        self.assertEqual(seen[0], 0)
        self.assertGreater(seen[1], 0)

    def test_targeted_field_centres_on_the_foe(self):
        field = dict(half=[10, 10, 10], rounds=3, tags=["silent"], target=True)
        rule = dict(time="main", effects=[dict(op="mod", stat="ac", value=0, group="hush", until="end", turns=1)])
        for seed in range(4):
            state = scene(seed, fields={"Hush": field}, rules={"Hush": rule})
            with self.subTest(seed=seed):
                logs = self.parity(state, [{"main": "Hush"}, {}, {}])
                self.assertEqual(logs[0][0]["zones"], [dict(min=[-5, -10, -10], max=[15, 10, 10], tags=["silent"],
                                                            start=1, end=3)])

    def test_existing_zones_keep_their_order(self):
        zones = [dict(tags=["rough"], max=[50, 50, 5], min=[40, 40, 0])]
        logs = self.parity(scene(0, [DARKNESS], zones=zones), [{"main": "Darkness"}, {}])
        self.assertEqual(list(logs[0][0]["zones"][0]), ["tags", "max", "min"])
        self.assertEqual(list(logs[0][0]["zones"][1]), ["min", "max", "tags", "start", "end", "radius"])

    def test_unsupported_shapes_are_explicit(self):
        base = scene(0, [DARKNESS])
        cases = [
            (lambda s: s["actors"][0]["fields"]["Darkness"].update(rounds=0), "field record"),
            (lambda s: s["actors"][0]["fields"]["Darkness"].update(half=[-1, 0, 0]), "field record"),
            (lambda s: s["actors"][0]["fields"]["Darkness"].update(tags="dark"), "field record"),
            (lambda s: s["actors"][0]["fields"]["Darkness"].update(target=1), "field record"),
            (lambda s: s["actors"][0]["fields"]["Darkness"].update(shape="cone"), "field record"),
            (lambda s: s["actors"][0]["fields"].update(Nonesuch=s["actors"][0]["fields"]["Darkness"]),
             "fields name an unknown rule"),
        ]
        for change, reason in cases:
            with self.subTest(reason=reason), bridge.native(self.exe, "replay"):
                s = with_tape(base, [])
                change(s)
                with self.assertRaises(bridge.Unsupported) as caught:
                    bridge.turn(s, {"main": "Darkness"})
                self.assertEqual(str(caught.exception), reason)
        # A sphere the extent does not fit: the reference raises when it
        # lays the zone (terrain.validate); the kernel names it.
        s = with_tape(base, [])
        s["actors"][0]["fields"]["Darkness"]["radius"] = 15
        with self.assertRaisesRegex(ValueError, "invalid sphere"):
            r.step(copy.deepcopy(s), {"main": "Darkness"})
        with bridge.native(self.exe, "replay"), self.assertRaises(bridge.Unsupported) as caught:
            bridge.turn(s, {"main": "Darkness"})
        self.assertEqual(str(caught.exception), "field zone")
        # Darkness laid where a sense acts on an unseen foe: senses past
        # hiding zones run on the kernel too.
        for seed in range(6):
            s = scene(seed, [DARKNESS])
            s["sheets"][1]["card"]["senses"] = {"scent": {"range": 30}}
            self.parity(s, [{"main": "Darkness"}, {}, {}])
        # Silence hides nobody.
        s = scene(0, [SILENCE])
        s["sheets"][1]["card"]["senses"] = {"scent": {"range": 30}}
        self.parity(s, [{"main": "Silence"}, {}])

    def test_pit_field_spells_replay(self):
        """The default pit: Rilvyr's Faerie Fire, darkness and Dancing Lights
        and Arik's Shadow Arts silence and darkness, tried first on every
        turn, replay on the kernel over many seeds."""
        # One of each per actor: whoever acts on a turn takes its own try.
        plan = [("Shadow Arts silence", "Faerie Fire"), ("Shadow Arts darkness", "Drow darkness"),
                ("Dancing Lights",)]
        tries = {k: [{"main": n} for n in plan[k // 2]] for k in range(6)}
        created, outlined, seen = 0, 0, set()
        for seed in SEEDS:
            setup = dict(cl.SAMPLE, seed=seed)
            trace, final, _ = cl.record(cl.pit_state(setup), cl.pit_planner(setup["mode"], 8, tries),
                                        setup=setup, step=cl.r.step)
            with self.subTest(seed=seed), bridge.native(self.exe, "replay"):
                matched, reason, result = prefix(trace, cl.pit_state(setup))
                self.assertIsNone(reason, f"attempt {matched}")
                self.assertFalse(result["diverged"], result)
            events = [x["event"] for a in trace["attempts"] for x in a.get("events") or [] if "event" in x]
            tags = sorted(t for e in events if "created" in e for t in e["created"]["tags"])
            created += bool(tags)
            seen.update(tags)
            outlined += any(m["group"] == "faerie fire" for u in final["units"] for m in u["mods"])
        self.assertEqual(created, len(SEEDS))
        self.assertEqual(seen, {"dark", "shadowy", "silent", "light"})
        self.assertGreater(outlined, 0)


if __name__ == "__main__":
    unittest.main()
