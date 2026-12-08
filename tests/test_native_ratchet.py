"""Refusal ratchet: the set of kernel Unsupported reasons a scene grid reaches.

Every scene below is recorded live on the Python reference (``roster.step``)
and replayed on the kernel turn (``kernel_bridge.turn``). A replay either
matches the recording attempt by attempt, or stops at a named step the kernel
does not resolve yet (``kernel_bridge.Unsupported``). The test collects, per
scene, the reason it stops with (or null for a clean replay) and compares it
with the pin in ``migration/refusals_reached.json``
(``{"scenes": {family: {name: reason-or-null}}}``):

- a scene that refuses where the pin does not say so with that reason fails
  the test: a new scene that refuses (even with a reason its family already
  pins), a pinned-clean scene that starts refusing, or a changed reason;
- a pinned refusal that is no longer reached fails the test too, so that the
  pin shrinks with the kernel: set the scene to null in the same change;
- a scene added to or removed from the grid fails until the pin lists it.

The pin may only shrink. ``python migration/refusals.py ratchet`` runs the grid
and prints the differences; ``--write`` rewrites the pin, and refuses to add a
refusal unless ``--allow-new`` is given (which a reviewer must justify). After a pin
change, ``python migration/refusals.py write`` regenerates
``migration/REFUSALS.md``.

The grid is a reduced but representative cut of the coverage sweep: the
committed traces, the control scenes, the combat spells (plain, silenced and
cones), the sensing scenes, the roster example scene, the toward declarations,
the dragon arrival and shared-body fixtures, the historical roster excerpts,
the handoff-loaded encounters, Retsu's ruled fresh sense, the exhibition
sheets, a pit grid over every mode, and the pit policy extras (dark zones,
delay_stun, reserve_save, omitted death throes, caution, familiarity and
skill tiers). A divergence fails the test outright.
"""

import collections
import copy
import json
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "examples" / "roster"),
                str(ROOT / "tests"), str(ROOT / "migration"), str(ROOT)]
import combat_log as cl  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
import native_gate  # noqa: E402

PIN = ROOT / "migration" / "refusals_reached.json"


def fixed(plans):
    """A planner that declares ``plans[k]`` (a list of tries) on turn k."""
    def choose(state, history):
        done = sum(1 for e in history if e["kind"] == "turn")
        return list(plans[done]) if done < len(plans) else None
    return choose


def turns(n, plan=None):
    return fixed([[plan or {}]] * n)


# ---------------------------------------------------------------- scenes
# Each scene is (family, name, build, planner). ``build`` returns a fresh
# opening state; ``planner`` follows combat_log.record.


def committed():
    """The committed traces replay as recorded (no live recording)."""
    out = []
    for path in sorted((ROOT / "migration" / "combat_log").glob("*.trace.json")):
        out.append(("committed", path.name, path, None))
    return out


def controls():
    import test_control_fixtures as C
    import test_native_turn as T

    out = []
    for scene, (setup, plans) in T.SCENES.items():
        s = dict(setup, seed=1)
        out.append(("controls:scenes", f"{scene}:1", lambda s=s: T.build(s), fixed(plans)))
    for seed in (0, 1):
        d, w, m, o = (dict(x, seed=seed) for x in (cl.DUEL, cl.DUEL_WOUNDS, cl.DUEL_MOVE, cl.OPPORTUNITY))
        out += [
            ("controls:samples", f"duel:{seed}", lambda d=d: cl.duel_state(d), cl.duel_planner),
            ("controls:samples", f"wounds:{seed}", lambda w=w: cl.duel_state(w), cl.duel_planner),
            ("controls:samples", f"move:{seed}", lambda m=m: cl.duel_state(m), cl.duel_move_planner),
            ("controls:samples", f"opportunity:{seed}", lambda o=o: cl.opportunity_state(o), cl.opportunity_planner),
        ]

    def duel(seed):
        return r.start([C.HOB, copy.deepcopy(C.HOB)],
                       [dict(id="H1", team="a", position=[0, 0, 0]), dict(id="H2", team="b", position=[5, 0, 0])],
                       seed, scoped=True)

    def caster(gap):
        return r.start([C.EVOKER, C.HOB], [dict(id="Evoker", team="a", position=[0, 0, 0]),
                                           dict(id="Hob", team="b", position=[gap, 0, 0])], 3, scoped=True)

    def summon(gap):
        return r.start([C.EVOKER, C.RAT, C.HOB],
                       [dict(id="Evoker", team="a", position=[0, 0, 0]),
                        dict(id="Rat", team="a", position=[gap - 5, 0, 0], summoned_by="Evoker"),
                        dict(id="Hob", team="b", position=[gap, 0, 0])], 3, scoped=True)

    cast = lambda s, h: [{"main": "Magic Missile"}, {"main": "Ray of Frost"}, {}]  # noqa: E731
    out += [("controls:fixtures", "duel", lambda: duel(0), lambda s, h: [{}])]
    out += [("controls:fixtures", f"caster:{gap}", lambda gap=gap: caster(gap), cast) for gap in (5, 20)]
    out += [("controls:fixtures", f"summon:{gap}", lambda gap=gap: summon(gap),
             lambda s, h: [{"main": "Summon Monster I"}, {"main": "Magic Missile"}, {}]) for gap in (5, 30)]
    for opportunity, first in (("auto", True), (None, True), ("auto", False)):
        plans = ([[{}], [{"main": "Magic Missile"}], [{}], [{"main": "Magic Missile"}, {}]] if first
                 else [[{"main": "Magic Missile"}], [{}]] * 2)
        plans = [p + [{"main": "Quarterstaff"}, {"main": "Longsword"}, {"main": "pass"}] for p in plans]
        out.append(("controls:interruption", f"{opportunity}:{first}",
                    lambda o=opportunity, f=first: C.Interruption.duel(None, 0, opportunity=o, hob_first=f),
                    fixed(plans)))
    return out


def handoff():
    """A following encounter opened from an exported handoff record."""
    import encounter_handoff as h

    out = []
    for stem in ("opportunity-7", "interrupt-7"):
        def build(stem=stem):
            trace = json.loads((ROOT / "migration" / "combat_log" / f"{stem}.trace.json").read_text(encoding="utf8"))
            initial, final = h.committed(trace)
            record = h.export(trace, initial, final, authority="simulation", encounter=stem)
            return h.load(record, cl.BUILDERS[trace["setup"]["fixture"]](trace["setup"]), authority="simulation")
        out.append(("handoff", stem, build, fixed([[dict(main="Magic Missile"), {}]] * 6)))
    return out


def spells():
    import combat_spells
    import test_combat_spells as S
    from test_characters import card

    fight = S.CombatSpells().fight
    out = []
    plain = sorted(combat_spells.SUPPORTED - set(combat_spells.CONES) - set(combat_spells.SUMMONS))
    for name in plain:
        level = combat_spells.CURES[name][0] if name in combat_spells.CURES else 1
        out.append(("spells", name, lambda name=name, level=level: fight(name, level=1, spell_level=level, sr=0),
                    fixed([[{"main": "Cast"}], [{}], [{}]])))
    for name in plain[:2]:
        silent = dict(min=[-1, -1, -1], max=[1, 1, 1], tags=["silent"])
        out.append(("spells:silenced", name, lambda name=name: fight(name, zone=silent, sr=0),
                    fixed([[{"main": "Cast"}, {}], [{}]])))
    for name, (_, _, _, length) in combat_spells.CONES.items():
        def caster(name):
            return card("Caster", hp=300, pools={"slot": {"max": 1}},
                        abilities={"Cast": dict(transcription=name, params=dict(
                            level=30, spell_level=1, concentration=15, cost={"slot": 1}, dc=18))})

        def walled(name=name, length=length):
            entries = [("Aim", "b", [5, 0, 0]), ("Ally", "a", [5, 1, 0]), ("Behind", "b", [-5, 0, 0]),
                       ("Far", "b", [length + 1, 0, 0])]
            reports = [caster(name)] + [card(x, hp=300, saves={"ref": -30}, sr=0) for x, _, _ in entries]
            actors = [dict(id="Caster", team="a", position=[0, 0, 0])]
            actors += [dict(id=x, team=t, position=p) for x, t, p in entries]
            wall = dict(min=[3, 2, -1], max=[5, 4, 1], tags=["solid"])
            s = r.start(reports, actors, 15, scoped=True, zones=[wall])
            s["order"] = list(range(len(actors)))
            return s

        def open_ground(name=name):
            s = r.start([caster(name), card("Target", hp=300, saves={"ref": 0}, sr=0)],
                        [dict(id="Caster", team="a", position=[0, 0, 0]),
                         dict(id="Target", team="b", position=[5, 0, 0])], 15, scoped=True)
            s["order"] = [0, 1]
            return s

        out.append(("spells:cone-walled", name, walled, fixed([[{"main": "Cast", "target": "Aim"}]])))
        out.append(("spells:cone", name, open_ground, fixed([[{"main": "Cast"}], [{}], [{}]])))
    return out


def sensing():
    import test_control_fixtures as C
    import test_sensing as SN

    E, H = SN.EVOKER, SN.HOB
    out = []
    for hearing in (True, False):
        def listen(hearing=hearing):
            return SN.scene(0, [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30),
                                dict(id="Hob", team="b", position=[40, 0, 0], speed=30, invisible=True)],
                            [E, H], [1, 0], None, hearing)
        out.append(("sensing:invisible", f"hearing={hearing}", listen,
                    fixed([[dict(move=[30, 0, 0], main="pass")], [{}], [{}],
                           [{"main": "Quarterstaff", "target": "Hob"}, {}]] + [[{}]] * 4)))
    for sense in ("blindsense", "blindsight", "tremorsense", "scent"):
        def sensed(sense=sense):
            return SN.scene(0, [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30,
                                     senses={sense: dict(range=30)}),
                                dict(id="Hob", team="b", position=[20, 0, 0], speed=30, invisible=True)],
                            [E, H], [1, 0], None, False)
        out.append(("sensing:senses", sense, sensed,
                    fixed([[dict(move=[15, 0, 0], main="pass")], [{"main": "Magic Missile", "target": "Hob"}, {}]]
                          + [[{}]] * 4)))

    def unseen():
        s = r.start([C.EVOKER, C.HOB], [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30),
                                        dict(id="Hob", team="b", position=[5, 0, 0], speed=30, invisible=True)],
                    0, scoped=True)
        s["order"] = [1, 0]
        for u in s["units"]:
            u["native"]["hp"] = 60
        return s
    out.append(("sensing:invisible", "unseen-adjacent", unseen, turns(6)))
    return out


def roster_examples():
    import characters
    import replay as RP
    import test_native_turn as T

    data = json.loads((ROOT / "examples" / "roster" / "scene.json").read_text(encoding="utf8"))

    def scene(preserve=False):
        s = r.start([characters.load(ROOT / "examples" / "roster" / x["sheet"]) for x in data["actors"]],
                    data["actors"], 0, True, data.get("zones"))
        if preserve:
            s["preserve_concealment"] = ["visitor"]
        return s

    def scene_planner(state, history):
        if sum(1 for e in history if e["kind"] == "turn") >= 12:
            return None
        t = r.Turn(copy.deepcopy(state))
        return [data["plans"].get(str(t.round), {}).get(t.ids[t.i], {})]

    def zoned_duel():
        import test_control_fixtures as C
        return r.start([C.HOB, copy.deepcopy(C.HOB)],
                       [dict(id="H1", team="a", position=[0, 0, 0]), dict(id="H2", team="b", position=[5, 0, 0])],
                       0, scoped=True, zones=[dict(min=[20, 20, 0], max=[30, 30, 10], tags=["dark"])])

    def volley():
        effects = [dict(op="profile", ranged=True, max_range=160, accuracy=b, deceptive=-8, dice="8d6", bonus=11,
                        riders=[dict(kind="electricity", value="6d6")]) for b in (22, 20, 20)]
        reports = [RP.card("Arik", 270, touch=10), RP.card("Retsu", 211, 295, ac=22, dodge=12, touch=10),
                   RP.card("Aspect", 270, touch=10, abilities={"Arsenal": dict(time="main", effects=effects)})]
        actors = [dict(id="Arik", team="shared", position=[5, 0, 0]),
                  dict(id="Retsu", team="opposition", position=[10, 0, 0]),
                  dict(id="Aspect", team="shared", position=[0, 0, 0], speed=5, shared_hp="Arik")]
        s = r.start(reports, actors, 0, True)
        s.update(order=[0, 1, 2], index=26)
        return s

    toward = lambda: cl.duel_state(dict(cl.DUEL_MOVE, seed=0))  # noqa: E731
    dest = [1.4151353070226982, 608.3111705492872, 50.80068676914135]

    def withdrawal():
        origin = [1.4151353070226982, 508.3111705492873, 50.80068676914135]
        people = [dict(id="Arik", team="Arik", position=[0, 0, 0]), dict(id="Force", team="Force", position=[0, 0, 0]),
                  dict(id="Arauthator", team="Arauthator", arrival=7, position=origin, fly=100, exit=dest)]
        s = r.start([T.replay_card("Arik", 196), T.replay_card("Force", 1, 877), T.replay_card("Arauthator", 313)],
                    people, 0, True)
        s.update(order=[0, 1, 2], index=38)
        s["units"][1]["native"]["hp"] = -12
        return s

    def regenerating():
        s = T.arrival_fixture()
        s["actors"][2]["regeneration"] = 5
        s["actors"][2]["regen_start"] = 2
        return s

    return [
        ("roster:scene", "scene.json", scene, scene_planner),
        ("roster:scene", "preserve_concealment", lambda: scene(True), scene_planner),
        ("roster:zones", "dark-zone-duel", zoned_duel, lambda s, h: [{}]),
        ("roster:toward", "toward-actor", toward, fixed([[{"toward": "H2"}, {}], [{}]] * 2)),
        ("roster:toward", "toward-point", toward, fixed([[{"toward": [30, 0, 0]}, {}], [{}]] * 2)),
        ("dragon", "arrival", T.arrival_fixture, turns(12)),
        ("dragon", "arrival-late", lambda: T.arrival_fixture(arrival=3), turns(12)),
        ("dragon", "exit", T.arrival_fixture, fixed([[{}], [{}], [{"move": [0, 0, 25.0]}, {}]] + [[{}]] * 6)),
        ("dragon", "shared", T.shared_fixture, fixed([[{"main": "pulse"}, {}]] * 8)),
        ("dragon", "aloft", lambda: T.aloft(40, "safe", "end"), turns(6)),
        ("dragon", "regeneration", regenerating, turns(12)),
        ("campaign:historical", "volley", volley,
         fixed([[{}], [{}], [dict(move=[0, 5, 0], target="Retsu", main="Arsenal"), {}]] + [[{}]] * 6)),
        ("campaign:historical", "withdrawal", withdrawal, fixed([[dict(move=dest, exit=True)]])),
    ]


def campaign():
    """Campaign sheets other than the pit: Retsu's ruled fresh sense and the
    exhibition Arik and Rilvyr cards on the roster."""
    import abilities
    import retsu_fresh
    import sheets
    import test_sensing as SN
    from exhibition import configure

    def retsu():
        retsu = dict(id="Retsu", team="a", position=[0, 0, 0], speed=30, senses=retsu_fresh.spiritual_sense())
        hob = dict(id="Hob", team="b", position=[40, 0, 0], speed=30, invisible=True)
        return SN.scene(1, [retsu, hob], [SN.EVOKER, SN.HOB], [1, 0], hearing=False)

    folder = ROOT / "examples" / "characters"

    def exhibition(mode):
        arik, rilvyr = configure(*(json.loads((folder / f"{k}.json").read_text(encoding="utf8"))
                                   for k in ("arik", "rilvyr")), mode)
        native = json.loads((folder / "rilvyr-native.json").read_text(encoding="utf8"))
        reports = [abilities.validate(sheets.compile_sheet(x)) for x in ([arik], [rilvyr, native])]
        return r.start(reports, [dict(id="Arik", team="a", position=[0, 0, 0]),
                                 dict(id="Rilvyr", team="b", position=[5, 0, 0])], 7, True)

    out = [("campaign:retsu-fresh", "spiritual-sense", retsu, turns(4, dict(main="pass")))]
    out += [("campaign:exhibition", mode, lambda mode=mode: exhibition(mode), turns(8))
            for mode in ("control", "hold", "luck", "monk")]
    return out


# The pit: every mode once, alternating the default school at 5 ft and the
# mobile school at 30 ft, adaptive revision 2, PIT_TURNS turns.
MODES = ("layered", "measured", "quiet", "reveal", "recover", "open", "bound", "lapse", "escalate",
         "control", "unarmed", "talons")
PIT_TURNS = 30
_PIT = {}


def pit_state(mode, school, gap, seed, weapon_disarm=False, **extra):
    import pit

    key = (mode, school, weapon_disarm)
    if key not in _PIT:
        _PIT[key] = pit.prepare(mode, school, weapon_disarm=weapon_disarm)
    policy = {k: extra.pop(k) for k in ("delay_stun", "reserve_save", "stun_duration") if k in extra}
    s = pit.setup(copy.deepcopy(_PIT[key]), gap, seed, adaptive=True, trace=True,
                  revision=extra.pop("revision", 2), **extra)
    s.update(policy)
    return s


def pits():
    out = []
    for k, mode in enumerate(MODES):
        school, gap = (("default", 5), ("mobile", 30))[k % 2]
        out.append(("pit", f"{mode}:{school}:{gap}", lambda m=mode, s=school, g=gap, k=k: pit_state(m, s, g, k),
                    None))
    dark = [dict(min=[-200, -200, -10], max=[200, 200, 40], tags=["dark"])]
    extras = {
        "pit:weapon-disarm": dict(weapon_disarm=True),
        "pit:stun-duration": dict(stun_duration="current"),
        "pit:delay-stun": dict(delay_stun=[0]),
        "pit:reserve-save": dict(reserve_save=[1]),
        "pit:omit-death-throes": dict(omit_death_throes=True),
        "pit:familiar": dict(familiar={"Arik": ["Rilvyr"]}),
        "pit:skill": dict(skill={"Arik": "veteran", "Rilvyr": "novice"}),
        "pit:caution": dict(caution={"Arik": -1}),
        "pit:dark-zone": dict(zones=dark),
    }
    for family, extra in extras.items():
        out.append((family, "measured", lambda e=extra: pit_state("measured", "default", 5, 3, **copy.deepcopy(e)),
                    None))
    return out


def grid():
    return committed() + controls() + handoff() + spells() + sensing() + roster_examples() + campaign() + pits()


# ---------------------------------------------------------------- run


def replay(trace, initial):
    """Replay on the kernel: (reason or None, diverged check or None)."""
    try:
        check = cl.replay(trace, initial, step=bridge.turn)
    except bridge.Unsupported as exc:
        return str(exc), None
    return None, (check if check["diverged"] else None)


def run(exe, scenes=None, log=None):
    """Run the grid on ``exe``. Returns (reached {family: {name: reason or
    None}}, problems)."""
    reached = collections.defaultdict(dict)
    problems = []
    with bridge.native(exe, "replay"):
        for family, name, build, planner in scenes if scenes is not None else grid():
            started = time.time()
            reached.setdefault(family, {})
            label = f"{family}:{name}"
            try:
                if planner is None and isinstance(build, Path):
                    trace = json.loads(build.read_text(encoding="utf8"))
                    initial = cl.BUILDERS[trace["setup"]["fixture"]](trace["setup"])
                else:
                    if planner is None:  # a pit scene
                        mode = name.split(":")[0]
                        planner = cl.pit_planner(mode, PIT_TURNS)
                    trace, _, _ = cl.record(build(), planner, setup=dict(scene=label), step=r.step)
                    initial = build()
            except Exception as exc:  # noqa: BLE001
                problems.append(f"{label}: the reference recording failed: {type(exc).__name__}: {exc}")
                continue
            reason, diverged = replay(trace, initial)
            if name in reached[family]:
                problems.append(f"{label}: two scenes share this label")
            reached[family][name] = reason
            if diverged:
                problems.append(f"{label}: kernel replay diverged: {json.dumps(diverged, default=str)[:400]}")
            if log:
                log(f"{time.time() - started:6.2f}s {label} {reason or ''}")
    return {k: dict(sorted(v.items())) for k, v in sorted(reached.items())}, problems


def pinned():
    return json.loads(PIN.read_text(encoding="utf8"))


def labels(scenes):
    """{(family, name): reason or None} of a {family: {name: reason}} map."""
    return {(family, name): reason for family, named in scenes.items() for name, reason in named.items()}


def by_family(scenes):
    """{family: [reasons]}: the distinct reasons each family's scenes reach."""
    return {family: sorted({r for r in named.values() if r is not None}) for family, named in scenes.items()}


def compare(reached, pin):
    """Differences from the pin, per scene: (new, gone, scenes changed).

    ``new`` lists (family, name, reason) for every scene that refuses where
    the pin does not record that reason for it: a scene the pin lacks, a
    pinned-clean scene, or a changed reason. ``gone`` lists (family, name,
    reason) for every pinned refusal the scene no longer reaches (it replays
    clean, refuses otherwise, or left the grid). ``scenes changed`` is true
    when the grid's scene labels differ from the pin's."""
    actual, expected = labels(reached), labels(pin["scenes"])
    new = sorted((f, n, r) for (f, n), r in actual.items() if r is not None and expected.get((f, n)) != r)
    gone = sorted((f, n, r) for (f, n), r in expected.items() if r is not None and actual.get((f, n)) != r)
    return new, gone, sorted(actual) != sorted(expected)


@unittest.skipUnless(native_gate.NATIVE, "Rust unavailable")
class RefusalRatchet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = native_gate.kernel()

    def test_reached_refusals_match_the_pin(self):
        reached, problems = run(self.exe)
        self.assertEqual(problems, [])
        new, gone, changed = compare(reached, pinned())
        self.assertEqual(new, [], "new refusals reached (a new reason, or a pinned reason from a scene that "
                                  "did not refuse with it): port them, or justify and pin them")
        self.assertEqual(gone, [], "pinned refusals no longer reached: set those scenes to null in "
                                   "migration/refusals_reached.json (the ratchet only shrinks) and run "
                                   "python migration/refusals.py write")
        self.assertFalse(changed, "the grid's scenes changed: list them in the pin (null for a clean replay)")


class Inventory(unittest.TestCase):
    """The pin, the grid and migration/REFUSALS.md agree (no kernel needed)."""

    @classmethod
    def setUpClass(cls):
        import refusals

        cls.refusals = refusals

    def test_pin_shape(self):
        pin = pinned()
        self.assertEqual(sorted(pin), ["scenes"])
        self.assertEqual(list(pin["scenes"]), sorted(pin["scenes"]))
        for family, named in pin["scenes"].items():
            self.assertTrue(named, family)
            self.assertEqual(list(named), sorted(named), family)
            for name, reason in named.items():
                self.assertTrue(reason is None or (isinstance(reason, str) and reason), (family, name))

    def test_pin_names_the_grid_scenes(self):
        scenes = sorted((family, name) for family, name, _, _ in grid())
        self.assertEqual(len(scenes), len(set(scenes)), "two grid scenes share a label")
        self.assertEqual(scenes, sorted(labels(pinned()["scenes"])))

    def test_ratchet_only_shrinks(self):
        Z, C = "state key zones", "cone effect"
        pin = dict(scenes={"a": {"x": Z, "y": None}, "b": {"z": None}})
        self.assertEqual(compare({"a": {"x": Z, "y": None}, "b": {"z": None}}, pin), ([], [], False))
        # A new reason is new.
        self.assertEqual(compare({"a": {"x": C, "y": None}, "b": {"z": None}}, pin)[0], [("a", "x", C)])
        # A pinned reason from another family is new.
        self.assertEqual(compare({"a": {"x": Z, "y": None}, "b": {"z": Z}}, pin)[0], [("b", "z", Z)])
        # A pinned-clean scene in a pinned family that reaches the family's
        # pinned reason is new.
        self.assertEqual(compare({"a": {"x": Z, "y": Z}, "b": {"z": None}}, pin), ([("a", "y", Z)], [], False))
        # A new scene in a pinned family that reaches the family's pinned
        # reason is new, and the grid's scenes changed.
        self.assertEqual(compare({"a": {"x": Z, "y": None, "w": Z}, "b": {"z": None}}, pin),
                         ([("a", "w", Z)], [], True))
        # A new clean scene changes the grid only.
        self.assertEqual(compare({"a": {"x": Z, "y": None, "w": None}, "b": {"z": None}}, pin), ([], [], True))
        # A pinned refusal no longer reached must leave the pin.
        self.assertEqual(compare({"a": {"x": None, "y": None}, "b": {"z": None}}, pin), ([], [("a", "x", Z)], False))
        # A scene that left the grid.
        self.assertEqual(compare({"a": {"y": None}, "b": {"z": None}}, pin), ([], [("a", "x", Z)], True))
        self.assertEqual(by_family(pin["scenes"]), {"a": [Z], "b": []})

    def test_refusals_md_is_current(self):
        text = (ROOT / "migration" / "REFUSALS.md").read_text(encoding="utf8")
        self.assertEqual(text, self.refusals.render(),
                         "migration/REFUSALS.md is stale: run python migration/refusals.py write")

    def test_every_site_is_classified(self):
        sites = self.refusals.sites()
        self.assertGreater(len(sites), 150)
        table = self.refusals.annotations()
        for line, _, template, context in sites:
            self.assertIsNotNone(self.refusals.classify(template, context, table), (line, template))
        # Every pinned reason has a documented scope (render raises otherwise).
        self.refusals.render()

    def test_caution_and_skill_tiers_are_input_guards(self):
        # Since #162 the kernel admits caution and per-actor tactics_revision
        # lists: only a malformed value is refused, and neither is pinned.
        table = self.refusals.annotations()
        found = {template: self.refusals.classify(template, context, table)
                 for _, _, template, context in self.refusals.sites()}
        self.assertEqual((found["caution"]["id"], found["caution"]["scope"]), ("state-shape", "input guard"))
        self.assertEqual(found["tactical revision"]["scope"], "input guard")
        states = next(c for c in table["classes"] if c["id"] == "state-keys")
        self.assertNotIn("state key caution", [k["reason"] for k in states["known"]])
        pinned_reasons = {r for reasons in self.refusals.by_family(pinned()).values() for r in reasons}
        self.assertFalse(pinned_reasons & {"state key caution", "tactical revision", "caution"})
        self.assertIsNone(pinned()["scenes"]["pit:caution"]["measured"])
        self.assertIsNone(pinned()["scenes"]["pit:skill"]["measured"])

    def test_a_new_refusal_needs_an_inventory_entry(self):
        text = 'fn fresh() {\n    return unsupported("brand new refusal");\n}\n'
        [(line, function, template, context)] = self.refusals.sites(text)
        self.assertEqual((line, function, template), (2, "fresh", "brand new refusal"))
        self.assertIsNone(self.refusals.classify(template, context))
        with self.assertRaisesRegex(ValueError, "without a literal reason"):
            self.refusals.sites("fn f() {\n    return unsupported(why);\n}\n")
        # The defender flags and the defender numbers share a template; the
        # source lines tell them apart.
        flag = self.refusals.classify("defender {k}", 'for k in ["all_out", "is_mob"] {')
        number = self.refusals.classify("defender {k}", 'for k in ["ac", "dr"] {')
        self.assertEqual((flag["id"], number["id"]), ("defender-flags", "unit-shape"))
        # A reason belongs to its literal site before a templated one.
        templates = ["{op} effect", "cone effect", "state key {k}"]
        self.assertEqual(self.refusals.template_for("cone effect", templates), "cone effect")
        self.assertEqual(self.refusals.template_for("relocate effect", templates), "{op} effect")
        self.assertIsNone(self.refusals.template_for("brand new refusal", templates))


class NativeRequired(unittest.TestCase):
    """NATIVE_REQUIRED=1 turns the native suites' skip into an error."""

    def suite(self, required):
        import os
        import shutil
        import subprocess

        path = os.pathsep.join(d for d in os.environ.get("PATH", "").split(os.pathsep)
                               if d and not shutil.which("cargo", path=d))
        env = dict(os.environ, PATH=path)
        env.pop("NATIVE_REQUIRED", None)
        if required:
            env["NATIVE_REQUIRED"] = "1"
        return subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p",
                               "test_native_scheduler.py"], cwd=ROOT, env=env, capture_output=True,
                              text=True, encoding="utf8")

    def test_missing_cargo_skips_or_errors(self):
        skipped = self.suite(False)
        self.assertEqual(skipped.returncode, 0, skipped.stderr)
        self.assertIn("skipped=1", skipped.stderr)
        failed = self.suite(True)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("NATIVE_REQUIRED=1 but cargo is not on PATH", failed.stderr)
        self.assertIn("errors=1", failed.stderr)
        self.assertNotIn("skipped", failed.stderr)


if __name__ == "__main__":
    unittest.main()
