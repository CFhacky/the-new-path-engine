"""One complete control turn owned by the Rust kernel.

The kernel receives the encounter state (compiled sheets included), the
declaration and a retained dice tape. It runs the whole turn itself: upkeep,
declaration checks, target choice, eligibility, the window sequence, costs,
the strike and its active defense (Parry), injury, the critical table, expiry
and the end of the turn. Python only supplies the state and renders the log.

Each test compares the kernel turn with the Python reference resolver on the
same dice: the ordered events, dice, costs, next state and cursor of accepted
turns; the reason, untouched state and cursor of refused declarations; and the
readable combat log built from the kernel's own events. A state or declaration
outside the kernel's slice must raise ``Unsupported``, never fall back.
"""

import collections
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "migration"), str(ROOT)]
import combat_log as cl, kernel_bridge as bridge, roster as r  # noqa: E402
from divergence import difference  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

SEEDS = range(12)


def dumps(x):
    return json.dumps(x, sort_keys=True)


def opening(seed, trace_choices=False):
    """A duel opening state and the dice of its scripted fight."""
    state = cl.duel_state(dict(seed=seed, trace_choices=trace_choices))
    sim, dice = copy.deepcopy(state), []
    while sim["winner"] is None:
        sim, log = r.step(sim, {})
        dice += log["dice"]
    state["tape"], state["cursor"] = [list(f) for f in dice], 0
    return state


def fight(state, step, plans=()):
    """Every turn to the end: [(next state, log)]."""
    out, plans = [], list(plans)
    while state["winner"] is None:
        state, log = step(state, plans.pop(0) if plans else {})
        out.append((state, log))
    return out


def refusal(step, state, plan):
    before, cursor = dumps(state), state.get("cursor")
    try:
        step(state, plan)
    except ValueError as exc:
        reason = str(exc)
    else:
        reason = None
    return reason, dumps(state) == before and state.get("cursor") == cursor


# Declarations the rules refuse at the opening turn, with the reference reason.
REFUSED = [
    {"bogus": 1},
    {"main": "Javelin"},
    {"main": 5},
    {"main": True},
    {"swift": "Longsword"},
    {"target": "H9"},
    {"power_attack": 1},
    {"power_attack": 2},
    {"power_attack": True},
    {"power_attack": [1]},
    {"expertise": 1},
    {"expertise": "x"},
    # Movement and Ready: the duel hobgoblins have no speed or standard action.
    {"move": [5, 0, 0]},
    {"move": [True, 0, 0]},
    {"path": []},
    {"path": "x"},
    {"move": [5, 0, 0], "path": [[5, 0, 0]]},
    {"ready": 5},
    {"ready": {"against": "Nobody", "when": "Longsword", "action": "Longsword"}},
    {"ready": {"against": "H2", "when": "Longsword", "action": "Longsword"}, "main": "Longsword"},
]


def lost_turn(state):
    """The same state with the acting hobgoblin losing this turn to a Critical."""
    s = copy.deepcopy(state)
    i = s["order"][s["index"] % len(s["order"])]
    native = s["units"][i]["native"]
    native["incapacitated"] = True
    native["critical_expires_after_own_turn"] = native["own_turns_completed"] + 1
    return s


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelTurn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def native(self):
        return bridge.native(self.exe, "replay")

    def test_accepted_turns_match_the_reference(self):
        counts = collections.Counter()
        turns = 0
        for seed in SEEDS:
            for trace_choices in (False, True):
                state = opening(seed, trace_choices)
                reference = fight(copy.deepcopy(state), r.step)
                with self.native():
                    native = fight(copy.deepcopy(state),
                                   lambda s, p: bridge.turn(s, p, counts))
                with self.subTest(seed=seed, trace_choices=trace_choices):
                    self.assertEqual(len(reference), len(native))
                    for (a, la), (b, lb) in zip(reference, native):
                        self.assertEqual(dumps(la), dumps(lb))
                        self.assertEqual(dumps(a), dumps(b))
                    self.assertEqual(native[-1][0]["cursor"], len(state["tape"]))
                turns += len(native)
        self.assertGreater(turns, 100)
        for op in ("round_upkeep", "turn_upkeep", "finish", "window_choices", "action_window",
                   "attack_roll", "d20_check", "gate", "target", "contest", "armor_damage",
                   "injury_packet", "location", "critical", "save_outcome", "halve",
                   "hurt_split", "damage"):
            self.assertGreater(counts[op], 0, op)

    def test_reply_options(self):
        """Checkpoints and the static keys can be left out; nothing else moves."""
        import subprocess

        state = opening(0)

        def ask(**turn):
            proc = subprocess.run([str(self.exe)], input=json.dumps(dict(
                version=1, scope="replay", turn=dict(state=state, plan={}, **turn))) + chr(10),
                capture_output=True, text=True, check=True)
            return json.loads(proc.stdout.splitlines()[0])

        full = ask()
        self.assertTrue(full["checkpoints"])
        for key in ("sheets", "tape"):
            self.assertEqual(full["state"][key], json.loads(json.dumps(state[key])))
        slim = ask(checkpoints=False, echo_static=False)
        self.assertEqual(slim["checkpoints"], [])
        self.assertEqual(slim["log"], full["log"])
        self.assertEqual(slim["transitions"], full["transitions"])
        self.assertEqual(slim["state"], {k: v for k, v in full["state"].items()
                                         if k not in ("sheets", "tape", "bundles")})
        for bad in (dict(checkpoints=1), dict(echo_static="no"), dict(extra=True)):
            self.assertIn("error", ask(**bad))
        # The bridge restores the static keys as fresh copies in input order.
        with self.native():
            after, _ = bridge.turn(copy.deepcopy(state), {})
        self.assertEqual(list(after), list(r.step(copy.deepcopy(state))[0]))
        self.assertEqual(after["sheets"], state["sheets"])

    def test_lost_turn_matches_the_reference(self):
        # A Critical-suppressed turn runs upkeep and expiry but no windows, so
        # declarations for its windows are not examined.
        state = lost_turn(opening(0, trace_choices=True))
        for plan in ({}, {"main": "Javelin"}, {"target": "H9"}):
            a = r.step(copy.deepcopy(state), plan)
            with self.native():
                b = bridge.turn(copy.deepcopy(state), plan)
            self.assertEqual(dumps(a), dumps(b), plan)
            self.assertTrue(b[1]["skipped"])
            self.assertFalse(b[0]["units"][b[1]["actor"]]["native"]["incapacitated"])
        expected = refusal(r.step, state, {"power_attack": 1})
        with self.native():
            self.assertEqual(refusal(bridge.turn, state, {"power_attack": 1}), expected)
        self.assertEqual(expected, ("cannot declare Power Attack on a lost turn", True))

    def test_refused_declarations_spend_nothing(self):
        state = opening(0)
        actor = state["actors"][state["order"][0]]["id"]
        plans = REFUSED + [{"target": actor}]
        expected = [refusal(r.step, state, plan) for plan in plans]
        with self.native():
            actual = [refusal(bridge.turn, state, plan) for plan in plans]
        for plan, a, b in zip(plans, expected, actual):
            self.assertIsNotNone(a[0], plan)
            self.assertEqual(a, b, plan)
            self.assertTrue(b[1], plan)
        # The recorded attempts agree too: no dice, no changes kept.
        for plan in plans:
            a, _ = cl.attempt(copy.deepcopy(state), plan, 0)
            with self.native():
                b, _ = cl.attempt(copy.deepcopy(state), plan, 0, bridge.turn)
            self.assertIsNone(difference(a, b), plan)
            self.assertEqual((b["kind"], b["dice_consumed"]), ("rejected", 0))
            self.assertTrue(b["committed_state_unchanged"])
        # A decided encounter refuses further turns the same way.
        done = fight(copy.deepcopy(state), r.step)[-1][0]
        for plan in ({}, {"main": "Longsword"}):
            expected = refusal(r.step, done, plan)
            with self.native():
                self.assertEqual(refusal(bridge.turn, done, plan), expected, plan)

    def test_combat_log_comes_from_kernel_events(self):
        title = cl.SAMPLES["duel-0"][0]
        path = ROOT / "migration" / "combat_log" / "duel-0.trace.json"
        committed = json.loads(path.read_text(encoding="utf8"))
        # Record the duel against the committed dice as a retained tape; the
        # digests then omit the tape itself.
        state = cl.duel_state(committed["setup"])
        state["tape"], state["cursor"] = [list(f) for f in committed["tape"]], 0
        with self.native():
            trace, final, initial = cl.record(state, cl.duel_planner, setup=dict(committed["setup"]),
                                              step=bridge.turn, retained=True)
            check = cl.replay(committed, cl.duel_state(committed["setup"]), step=bridge.turn)
        self.assertFalse(check["diverged"], check)
        self.assertEqual(final["cursor"], len(committed["tape"]))
        strip = lambda s: {k: v for k, v in s.items() if k not in ("tape", "cursor")}  # noqa: E731
        trace["initial_sha256"] = cl.digest(strip(initial))
        trace["final_sha256"] = cl.digest(strip(final))
        # Raw file hashes depend on the checkout's line endings; replay reports
        # them and never compares them, so neither does this.
        trace["provenance"] = committed["provenance"]
        self.assertIsNone(difference(committed, trace))
        kinds = collections.Counter(a["kind"] for a in trace["attempts"])
        self.assertEqual(kinds["rejected"], 3)
        command = "python scripts/combat_log.py verify migration/combat_log/duel-0.trace.json"
        rendered = cl.markdown(trace, title, command)
        self.assertEqual(rendered, (ROOT / "migration" / "combat_log" / "duel-0.md")
                         .read_text(encoding="utf8"))
        # The log explains the turn: what was legal, which defense was open,
        # and that a refused declaration drew and spent nothing.
        self.assertIn("Legal at this window: Longsword", rendered)
        self.assertIn("Defenses available: {'dodge': 'unresolved', 'parry': 10", rendered)
        self.assertIn("Dice consumed from the tape: 0", rendered)

    def test_unsupported_steps_are_explicit(self):
        state = opening(0)
        cases = [
            # The reference refuses with an interpreter-specific message.
            (state, {"move": [5, 0]}, "route point other than three numbers"),
            (dict(state, zones=[]), {}, "state key zones"),
            # Without a tape the kernel rolls the reference's seeded dice
            # (test_native_seeded); a tape that is not a list is refused.
            (dict(state, tape={}), {}, "dice without a retained tape"),
            # roster.start's shape: two or more creatures, one sheet, unit
            # and order slot each, the order a permutation of them.
            (dict(state, actors=state["actors"][:1], units=state["units"][:1],
                  sheets=state["sheets"][:1], order=[0]), {}, "roster shape"),
            (dict(state, order=[0, 0]), {}, "roster shape"),
            (dict(state, order=[1]), {}, "roster shape"),
        ]
        with self.native():
            for s, plan, why in cases:
                with self.subTest(why=why), self.assertRaises(bridge.Unsupported) as caught:
                    cl.attempt(copy.deepcopy(s), plan, 0, bridge.turn)
                self.assertIn(why, str(caught.exception))
        self.assertIsNotNone(refusal(r.step, state, {"move": [5, 0]})[0])


def planner(plans):
    def choose(state, history):
        done = sum(1 for e in history if e["kind"] == "turn")
        return plans[done] if done < len(plans) else None

    return choose


def ready(when, within=5, action="Longsword"):
    return {"ready": {"against": "Evoker", "when": when, "action": action, "within": within}}


# Scenes on the independent evoker and hobgoblin control fixtures. The first
# two are the committed samples' scripts; the rest vary the route, the range
# and the readied trigger.
SCENES = {
    "interrupt": (cl.INTERRUPT, cl.INTERRUPT_PLANS),
    "passing": (cl.PASSING, cl.PASSING_PLANS),
    "passing-wide": (cl.PASSING, [[ready("@move", 10)], [{"move": [20, 4, 0]}]]),
    "path": (cl.PASSING, [[ready("@move")], [{"path": [[5, 4, 0], [20, 4, 0]]}]]),
    "through": (cl.PASSING, [[ready("@move")], [{"move": [25, 0, 0]}]]),
    "retreat": (cl.INTERRUPT, [[ready("Magic Missile")], [{"move": [-20, 0, 0]}], [{}]]),
    "ray": (cl.INTERRUPT, [
        [ready("Ray of Frost")],
        [{"main": "Ray of Frost", "move": [5, 0, 0]}, {"main": "Quarterstaff", "move": [5, 0, 0]}],
        [{}],
    ]),
}
# Rays at a target with no hybrid Dodge resolve only past the defense gate (a
# confirmed critical); seeds 0, 1, 3, 5, 7 and 12 carry typed ray damage.
SCENES["ray-long"] = (cl.INTERRUPT, [[{}], [{"main": "Ray of Frost"}, {"main": "Quarterstaff"}, {}]] * 12)
# Summon Monster I: the casting takes a round, the dire rat arrives on the
# evoker's next turn, acts after it and leaves when the spell ends. Adjacent,
# the hobgoblin's blows during the casting call for Concentration.
SUMMONING = dict(cl.SUMMON, hob_hp=1000)
SCENES["summon"] = (SUMMONING, [[{"main": "Summon Monster I"}]] + [[{}]] * 17)
SCENES["summon-adjacent"] = (dict(cl.SUMMON, gap=5), [[{"main": "Summon Monster I"}]] + [[{}]] * 20)
SCENES["summon-fight"] = (dict(cl.SUMMON, gap=5, hob_hp=6), [[{"main": "Summon Monster I"}]] + [[{}]] * 30)
# A second casting finds no declared creature left to summon and is refused.
SCENES["summon-twice"] = (SUMMONING, [[{"main": "Summon Monster I"}], [{}], [{}],
                                      [{"main": "Summon Monster I"}, {}]] + [[{}]] * 8)

# A hobgoblin with (test-receipt) Cleave drops the rat and swings on at the
# evoker beside it.
SCENES["cleave"] = (dict(cl.SUMMON, gap=5, hob_feats=["Cleave"]), [[{"main": "Summon Monster I"}]] + [[{}]] * 30)
SCENES["great-cleave"] = (dict(cl.SUMMON, gap=5, hob_feats=["Cleave", "Great Cleave"]),
                          [[{"main": "Summon Monster I"}]] + [[{}]] * 30)


# The hobgoblin declares Power Attack (test receipt) on its turns; the
# declaration also prices its opportunity attacks and any Cleave swing.
POWER = dict(cl.SUMMON, gap=5, hob_feats=["Power Attack", "Cleave"])
SCENES["power-attack"] = (POWER, [[{"main": "Summon Monster I"}], [{}], [{"power_attack": 1}, {}]]
                          + [[{}], [{}], [{"power_attack": 2}, {}]] * 8)
SCENES["power-attack-guard"] = (dict(POWER, opportunity="auto"),
                                [[{"main": "Summon Monster I"}], [{}], [{"power_attack": 1}, {}]]
                                + [[{"main": "Magic Missile"}, {}], [{}], [{"power_attack": 1}, {}]] * 6)


# A 10 ft reach threatens the evoker's square at 10 ft and the squares it
# moves through.
REACH = dict(cl.OPPORTUNITY, gap=10, reach=10)
CAST = [{"main": "Magic Missile"}, {"main": "Quarterstaff"}, {}]
SCENES["reach-cast"] = (REACH, [[{"main": "pass"}], CAST] * 6)
SCENES["reach-withdraw"] = (REACH, [[{"main": "pass"}], [{"move": [-15, 0, 0]}], [{}], CAST])
# The rat threatens the hobgoblin, so the evoker's ray fires into melee (-4).
TUMBLER = dict(cl.OPPORTUNITY, tumble=8)
SCENES["tumble"] = (TUMBLER, [[{"main": "pass"}], [{"move": [-15, 0, 0], "tumble": True}], [{}], CAST] * 3)
SCENES["tumble-fast"] = (TUMBLER, [[{"main": "pass"}], [{"move": [-30, 0, 0], "tumble": True,
                                                          "accelerated_tumble": True}], [{}], CAST] * 3)
SCENES["tumble-past"] = (TUMBLER, [[{"main": "pass"}], [{"move": [10, 5, 0], "tumble": True,
                                                          "tumble_order": ["Hob"]}], [{}], CAST] * 3)
SCENES["tumble-unskilled"] = (cl.OPPORTUNITY, [[{"main": "pass"}], [{"move": [-15, 0, 0], "tumble": True},
                                                                    {"move": [-15, 0, 0]}], [{}], CAST])
SCENES["tumble-bad"] = (TUMBLER, [[{"main": "pass"}], [{"move": [-15, 0, 0], "tumble": True, "withdraw": True},
                                                       {"accelerated_tumble": True},
                                                       {"move": [-15, 0, 0], "tumble": True, "tumble_order": ["Nobody"]},
                                                       {"move": [-15, 0, 0], "tumble": "x"},
                                                       {"move": [-15, 0, 0], "tumble": True}], [{}], CAST])
SCENES["into-melee"] = (dict(cl.SUMMON, gap=10, rat_opportunity="auto"),
                        [[{"main": "Summon Monster I"}], [{}], [{}]]
                        + [[{"main": "Ray of Frost"}, {}], [{}], [{}]] * 8)



def build(setup):
    states = {"controls-summon": cl.summon_state, "controls-opportunity": cl.opportunity_state}
    return states.get(setup.get("fixture"), cl.control_state)(setup)


# What a scene may reach that the kernel turn does not resolve yet.
OPEN = set()


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelInterrupt(unittest.TestCase):
    """Ready, movement, spell interruption and Concentration on the kernel turn."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def native(self):
        return bridge.native(self.exe, "replay")

    def test_samples_come_from_kernel_events(self):
        for name in ("interrupt-7", "passing-0"):
            title = cl.SAMPLES[name][0]
            path = ROOT / "migration" / "combat_log" / f"{name}.trace.json"
            committed = json.loads(path.read_text(encoding="utf8"))
            plans = cl.INTERRUPT_PLANS if name.startswith("interrupt") else cl.PASSING_PLANS
            state = cl.control_state(committed["setup"])
            state["tape"], state["cursor"] = [list(f) for f in committed["tape"]], 0
            counts = collections.Counter()
            with self.native():
                trace, final, initial = cl.record(
                    state, planner(plans), setup=dict(committed["setup"]),
                    step=lambda s, p: bridge.turn(s, p, counts), retained=True)
                check = cl.replay(committed, cl.control_state(committed["setup"]), step=bridge.turn)
            with self.subTest(sample=name):
                self.assertFalse(check["diverged"], check)
                strip = lambda s: {k: v for k, v in s.items() if k not in ("tape", "cursor")}  # noqa: E731
                trace["initial_sha256"] = cl.digest(strip(initial))
                trace["final_sha256"] = cl.digest(strip(final))
                trace["provenance"] = committed["provenance"]
                self.assertIsNone(difference(committed, trace))
                command = f"python scripts/combat_log.py verify migration/combat_log/{name}.trace.json"
                rendered = cl.markdown(trace, title, command)
                self.assertEqual(rendered, (ROOT / "migration" / "combat_log" / f"{name}.md")
                                 .read_text(encoding="utf8"))
                self.assertGreater(counts["clock"], 0)
                self.assertGreater(counts["attack_roll"], 0)

    def test_scenes_replay_on_the_kernel(self):
        reached = collections.Counter()
        replayed = collections.Counter()
        for scene, (setup, plans) in SCENES.items():
            for seed in range(16):
                setup_seed = dict(setup, seed=seed)
                trace, _, _ = cl.record(build(setup_seed), planner(plans), setup=setup_seed)
                with self.subTest(scene=scene, seed=seed), self.native():
                    try:
                        check = cl.replay(trace, build(setup_seed), step=bridge.turn)
                    except bridge.Unsupported as exc:
                        self.assertIn(str(exc), OPEN)
                        reached[str(exc)] += 1
                        continue
                    self.assertFalse(check["diverged"], check)
                    replayed[scene] += 1
        # Every scene replays in full on some seeds; the rest stop only at a
        # named step the kernel does not resolve yet.
        for scene in SCENES:
            self.assertGreater(replayed[scene], 0, (scene, reached))

    def test_refused_declarations_spend_nothing(self):
        opening = cl.control_state(dict(cl.INTERRUPT, seed=3))
        opening["tape"], opening["cursor"] = [], 0
        held = copy.deepcopy(opening)
        held, _ = r.step(held, ready("Magic Missile"))
        held["cursor"] = 0
        cases = [
            (opening, {"ready": 5}),
            (opening, dict(ready("Magic Missile"), main="Longsword")),
            (opening, {"ready": {"against": "Nobody", "when": "Magic Missile", "action": "Longsword"}}),
            (opening, {"ready": {"against": "Hob", "when": "Magic Missile", "action": "Longsword"}}),
            (opening, ready("Fireball")),
            (opening, ready(5)),
            (opening, ready("Quarterstaff", action="Javelin")),
            (opening, ready("@move", -1)),
            (opening, ready("@move", True)),
            (opening, {"path": []}),
            (opening, {"move": [5, 0, 0], "path": [[5, 0, 0]]}),
            (opening, {"move": [True, 0, 0]}),
            (held, {"main": "Summon Monster I", "move": [5, 0, 0]}),
            (held, {"main": "Magic Missile", "move": [60, 0, 0]}),
            (held, {"main": "Magic Missile", "move": [20, 0, 0]}),
            (held, {"main": "Quarterstaff"}),
            (held, {"ready": {"against": "Hob", "when": "Longsword", "action": "Quarterstaff"}}),
        ]
        for state, plan in cases:
            expected = refusal(r.step, state, plan)
            with self.native():
                actual = refusal(bridge.turn, state, plan)
            with self.subTest(plan=plan):
                self.assertIsNotNone(expected[0])
                self.assertEqual(expected, actual)
                self.assertTrue(actual[1])


# ---------------------------------------------------------------- spell interruption

CONTROLS = ROOT / "examples" / "characters" / "controls"
COMBAT_LOG = ROOT / "migration" / "combat_log"


def control_sheet(name):
    import characters

    report = characters.compile_files([CONTROLS / f"{name}.json"])
    assert report["ready"], report["errors"]
    return report


EVOKER, HOB = control_sheet("evoker"), control_sheet("hobgoblin-warrior")
# The hobgoblin holds its first turn, the evoker casts in its reach, the
# hobgoblin swings, and the evoker casts again.
CASTING = [{"main": "pass"}, {"main": "Magic Missile"}, {}, {"main": "Magic Missile"}]


def caster_duel(seed, opportunity="auto", hob_first=True, gap=5, trace_choices=False):
    """test_control_fixtures.Interruption.duel: the evoker and a hobgoblin
    that may threaten it with an attack of opportunity."""
    hob = dict(id="Hob", team="b", position=[gap, 0, 0], speed=30, standard=["Longsword"])
    if not hob_first:
        hob["flat_footed"] = True
    if opportunity:
        hob["opportunity"] = opportunity
    state = r.start(
        [copy.deepcopy(EVOKER), copy.deepcopy(HOB)],
        [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30), hob], seed, scoped=True,
    )
    state["order"] = [1, 0] if hob_first else [0, 1]
    for u in state["units"]:
        u["native"]["hp"] = 60
    if trace_choices:
        state["trace_choices"] = True
    return state


def retained(state, plans):
    """The state with the dice of its live reference turns as a retained tape."""
    sim, dice = copy.deepcopy(state), []
    for plan in plans:
        if sim["winner"] is not None:
            break
        sim, log = r.step(sim, plan)
        dice += log["dice"]
    out = copy.deepcopy(state)
    out["tape"], out["cursor"] = [list(f) for f in dice], 0
    return out


def turns(step, state, plans):
    out = []
    for plan in plans:
        if state["winner"] is not None:
            break
        state, log = step(state, plan)
        out.append((state, log))
    return out


def at_cast(seed=7, **kw):
    """The evoker to act, after the hobgoblin's held turn (no dice)."""
    state = retained(caster_duel(seed, **kw), CASTING[:1])
    state, _ = r.step(state, CASTING[0])
    return state


def outcome(log, state):
    events = log["events"]
    if dict(cancelled="Magic Missile", actor=0, reason="opportunity") in events:
        return "opportunity"
    if dict(actor=0, cancelled="Magic Missile", reason="concentration") in events:
        return "lost"
    return "kept" if any("concentration" in e for e in events) else "unhurt"


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelSpellInterruption(unittest.TestCase):
    """Casting in a threatened square, owned by the kernel: the attack of
    opportunity, the Concentration check, the slot and the energy effect."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def native(self):
        return bridge.native(self.exe, "replay")

    def parity(self, state, plans, counts=None):
        reference = turns(r.step, copy.deepcopy(state), plans)
        with self.native():
            kernel_turns = turns(lambda s, p: bridge.turn(s, p, counts), copy.deepcopy(state), plans)
        self.assertEqual(len(reference), len(kernel_turns))
        for (a, la), (b, lb) in zip(reference, kernel_turns):
            self.assertEqual(dumps(la), dumps(lb))
            self.assertEqual(dumps(a), dumps(b))
        self.assertEqual(kernel_turns[-1][0]["cursor"], len(state["tape"]))
        return kernel_turns

    def test_living_caster(self):
        # A living caster may cast a living_self rule; requires is carried.
        for seed in range(6):
            state = caster_duel(seed, trace_choices=seed % 2 == 1)
            state["actors"][0]["living"] = True
            rules = state["sheets"][0]["rules"]
            rules["Magic Missile"]["living_self"] = True
            rules["Magic Missile"]["requires"] = ["Quarterstaff"]
            with self.subTest(seed=seed):
                self.parity(retained(state, CASTING), CASTING)

    def test_casting_under_threat_matches_the_reference(self):
        counts = collections.Counter()
        seen = collections.defaultdict(set)
        for seed in range(40):
            for trace_choices in (False, True):
                state = retained(caster_duel(seed, trace_choices=trace_choices), CASTING)
                with self.subTest(seed=seed, trace_choices=trace_choices):
                    played = self.parity(state, CASTING, counts)
                    after, log = played[1]
                    self.assertEqual(log["events"][1 + trace_choices]["opportunity_attack"], "Longsword")
                    kind = outcome(log, after)
                    seen[kind].add(seed)
                    slot = after["units"][0]["left"]["slot1"]
                    missiles = [e for e in log["events"] if e.get("effect") == "energy"]
                    if kind == "opportunity":
                        self.assertEqual(slot, 3)
                        self.assertTrue(after["units"][0]["native"]["incapacitated"])
                    else:
                        self.assertEqual(slot, 2)
                        self.assertEqual(len(missiles), 0 if kind == "lost" else 2)
                    if kind == "lost":
                        self.assertEqual(after["units"][1]["native"]["hp"], 60)
        self.assertEqual(set(seen), {"opportunity", "lost", "kept", "unhurt"})
        for kind, seed in (("opportunity", 12), ("lost", 7), ("kept", 0), ("unhurt", 1)):
            self.assertIn(seed, seen[kind], kind)
        for op in ("commit_ability", "ability_availability", "d20_check", "save_outcome", "halve",
                   "typed_damage", "damage", "attack_roll", "contest", "round_upkeep", "turn_upkeep"):
            self.assertGreater(counts[op], 0, op)

    def test_unthreatened_casts_match(self):
        cases = [
            (caster_duel(7, hob_first=False), [{"main": "Magic Missile"}, {}]),  # flat-footed
            (caster_duel(7, opportunity=None), CASTING),
            (caster_duel(3, gap=10), CASTING),
        ]
        for k, (state, plans) in enumerate(cases):
            state = retained(state, plans)
            played = self.parity(state, plans)
            casts = [log for _, log in played if log["id"] == "Evoker" and not log["skipped"]]
            self.assertTrue(casts)
            for log in casts:
                events = log["events"]
                self.assertFalse(any("opportunity_attack" in e or "concentration" in e for e in events))
                self.assertEqual(sum(e.get("effect") == "energy" for e in events), 2)
            if k == 0:
                # The flat-footed flag ends when the hobgoblin first acts.
                self.assertTrue(state["units"][1]["flat_footed"])
                self.assertNotIn("flat_footed", played[-1][0]["units"][1])

    def test_energy_drop_to_zero_matches(self):
        """A missile that drops the target resolves the critical table and its survival."""
        frail = at_cast(7, gap=10)
        frail["units"][1]["native"]["hp"] = 1
        plans = [{"main": "Magic Missile"}]
        for key in ("tape", "cursor"):
            frail.pop(key)
        frail = retained(frail, plans)
        played = self.parity(frail, plans)
        self.assertLessEqual(played[-1][0]["units"][1]["native"]["hp"], 0)

    def test_refused_casts_spend_nothing(self):
        plans = [
            ({"main": "Fireball"}, "illegal main action Fireball (unavailable)"),
            ({"main": "Magic Missile", "target": "Evoker"}, "target unavailable"),
            ({"power_attack": 1}, "requires qualified Power Attack"),
            ({"defensive": True}, "unknown declaration"),
            ({"expertise": 1}, "Combat Expertise requires a named melee attack action"),
        ]
        empty = at_cast(7)
        empty["units"][0]["left"]["slot1"] = 0
        # roster.Turn.eligible: a living_self rule needs a living caster.
        unliving = [at_cast(7, trace_choices=t) for t in (False, True)]
        for state in unliving:
            state["sheets"][0]["rules"]["Magic Missile"]["living_self"] = True
        cases = [(at_cast(7, trace_choices=t), plan, why) for t in (False, True) for plan, why in plans]
        cases += [
            (empty, {"main": "Magic Missile"}, "illegal main action Magic Missile (insufficient resources)"),
            (at_cast(7, gap=40), {"main": "Ray of Frost"}, "illegal main action Ray of Frost (profile range)"),
            (at_cast(7, gap=10), {"main": "Quarterstaff"}, "illegal main action Quarterstaff (profile range)"),
        ]
        cases += [(state, {"main": "Magic Missile"}, "illegal main action Magic Missile (requires a living caster)")
                  for state in unliving]
        for state, plan, why in cases:
            with self.subTest(plan=plan):
                expected = refusal(r.step, state, plan)
                self.assertEqual(expected, (why, True))
                with self.native():
                    self.assertEqual(refusal(bridge.turn, state, plan), expected)
                a, _ = cl.attempt(copy.deepcopy(state), plan, 0)
                with self.native():
                    b, _ = cl.attempt(copy.deepcopy(state), plan, 0, bridge.turn)
                self.assertIsNone(difference(a, b), plan)
                self.assertEqual((b["kind"], b["dice_consumed"], b["dice_drawn_in_discarded_copy"]),
                                 ("rejected", 0, []))
                self.assertTrue(b["committed_state_unchanged"])
                self.assertFalse(any(".left." in k for k in b["discarded_changes"]))

    def test_retained_replay_and_log_from_kernel_events(self):
        stem = "opportunity-7"
        title = cl.SAMPLES[stem][0]
        committed = json.loads((COMBAT_LOG / f"{stem}.trace.json").read_text(encoding="utf8"))
        state = cl.opportunity_state(committed["setup"])
        state["tape"], state["cursor"] = [list(f) for f in committed["tape"]], 0
        with self.native():
            trace, final, initial = cl.record(state, cl.opportunity_planner,
                                              setup=dict(committed["setup"]),
                                              step=bridge.turn, retained=True)
            check = cl.replay(committed, cl.opportunity_state(committed["setup"]), step=bridge.turn)
        self.assertFalse(check["diverged"], check)
        self.assertEqual(final["cursor"], len(committed["tape"]))
        strip = lambda s: {k: v for k, v in s.items() if k not in ("tape", "cursor")}  # noqa: E731
        trace["initial_sha256"] = cl.digest(strip(initial))
        trace["final_sha256"] = cl.digest(strip(final))
        trace["provenance"] = committed["provenance"]
        self.assertIsNone(difference(committed, trace))
        command = f"python scripts/combat_log.py verify migration/combat_log/{stem}.trace.json"
        rendered = cl.markdown(trace, title, command)
        self.assertEqual(rendered, (COMBAT_LOG / f"{stem}.md").read_text(encoding="utf8"))
        for text in (
            "takes an attack of opportunity with Longsword (Evoker: cast a spell (1 action casting time))",
            "Concentration 11 vs DC 18: loses Magic Missile",
            "Evoker's Magic Missile is lost (concentration)",
            "Evoker.left.slot1 3 → 2",
            "keeps Magic Missile",
            "Evoker → Hob: energy",
            "illegal main action Magic Missile (insufficient resources)",
            "Dice consumed from the tape: 0",
        ):
            self.assertIn(text, rendered)

    def test_spell_steps_outside_the_slice_are_explicit(self):
        base = at_cast(7)
        sheet_rule = copy.deepcopy(base)
        sheet_rule["sheets"][0]["rules"]["Magic Missile"]["provokes"] = "load a crossbow"
        receipt = copy.deepcopy(base)
        receipt["sheets"][0]["feat_checks"] = [dict(name="Mobility", status="pass")]
        by_form = copy.deepcopy(base)
        by_form["actors"][1]["opportunity"] = {"*": 5}
        source = copy.deepcopy(base)
        source["units"][1]["opportunity_source"] = 5
        cases = [
            (dict(base, summons={"Hob": {"by": "Evoker", "state": "pending"}}), {}, "summons record"),
            (by_form, {}, "opportunity rule"),
            (source, {}, "opportunity source"),
            (receipt, {"main": "Magic Missile"}, "Mobility receipt"),
            (sheet_rule, {"main": "Magic Missile"}, "provoking action load a crossbow"),
        ]
        with self.native():
            for s, plan, why in cases:
                with self.subTest(why=why), self.assertRaises(bridge.Unsupported) as caught:
                    cl.attempt(copy.deepcopy(s), plan, 0, bridge.turn)
                self.assertIn(why, str(caught.exception))

    def test_threatened_scenes_replay_on_the_kernel(self):
        # Live reference recordings replayed on the kernel, refused
        # declarations included: the ray drawn under threat is refused by the
        # reference (no hybrid Dodge) after its dice, or misses outright.
        scenes = {
            "ray": [[{"main": "pass"}], [{"main": "Ray of Frost"}, {"main": "Quarterstaff"}], [{}]],
            "staff": [[{"main": "pass"}], [{}], [{}], [{}]],
            "cast": [[{"main": "pass"}], [{"main": "Magic Missile"}], [{}], [{"main": "Magic Missile"}]],
        }
        replayed, rejected = collections.Counter(), 0
        for scene, plans in scenes.items():
            for seed in range(16):
                setup = dict(cl.OPPORTUNITY, seed=seed)
                trace, _, _ = cl.record(cl.opportunity_state(setup), planner(plans), setup=setup)
                rejected += sum(a["kind"] == "rejected" for a in trace["attempts"])
                with self.subTest(scene=scene, seed=seed), self.native():
                    try:
                        check = cl.replay(trace, cl.opportunity_state(setup), step=bridge.turn)
                    except bridge.Unsupported as exc:
                        self.assertEqual(str(exc), "ray or energy damage")
                        continue
                    self.assertFalse(check["diverged"], check)
                    replayed[scene] += 1
        for scene in scenes:
            self.assertGreater(replayed[scene], 0, scene)
        self.assertGreater(rejected, 0)


# ---------------------------------------------------------------- movement

def moving(seed, trace_choices=False, first=0, **opts):
    """The duel with speed 30 and opportunity attacks; `first` acts first."""
    state = cl.duel_state(dict(seed=seed, trace_choices=trace_choices, speed=30,
                               opportunity="auto", **opts))
    state["order"] = [first, 1 - first]
    return state


def mover_plan(state, done):
    """Retreat 20 ft out of reach, then close to 5 ft from outside reach."""
    i = state["order"][state["index"] % 2]
    x, foe = state["actors"][i]["position"], state["actors"][1 - i]["position"]
    if done == 0:
        return {"move": [x[0] - 20 if foe[0] > x[0] else x[0] + 20, x[1], x[2]]}
    if done == 1:
        step = 5 if foe[0] > x[0] else -5
        return {"move": [foe[0] - step, foe[1], foe[2]]}
    return {}


def drive(step, state, choose, limit=60):
    out = []
    while state["winner"] is None and len(out) < limit:
        state, log = step(state, choose(state, len(out)))
        out.append((state, log))
    return out


def taped(state, choose, limit=60):
    """The state with the dice of its reference fight as a retained tape."""
    dice = [f for _, log in drive(r.step, copy.deepcopy(state), choose, limit) for f in log["dice"]]
    out = copy.deepcopy(state)
    out["tape"], out["cursor"] = [list(f) for f in dice], 0
    return out


def scripted(plans):
    return lambda state, done: plans[done] if done < len(plans) else {}


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelMovement(unittest.TestCase):
    """Movement on the kernel turn: the speed budget, the move/main trade,
    withdrawal, and the attack of opportunity a move out of reach provokes."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def native(self):
        return bridge.native(self.exe, "replay")

    def parity(self, state, choose, counts=None, limit=60):
        state = taped(state, choose, limit)
        reference = drive(r.step, copy.deepcopy(state), choose, limit)
        with self.native():
            played = drive(lambda s, p: bridge.turn(s, p, counts), copy.deepcopy(state), choose, limit)
        self.assertEqual(len(reference), len(played))
        for (a, la), (b, lb) in zip(reference, played):
            self.assertEqual(dumps(la), dumps(lb))
            self.assertEqual(dumps(a), dumps(b))
        self.assertEqual(played[-1][0]["cursor"], len(state["tape"]))
        return played

    def test_provoked_move_matches_the_reference(self):
        counts = collections.Counter()
        seen = collections.defaultdict(set)
        for seed in range(30):
            for trace_choices in (False, True):
                state = cl.duel_state(dict(seed=seed, trace_choices=trace_choices, speed=30,
                                           opportunity="auto"))
                with self.subTest(seed=seed, trace_choices=trace_choices):
                    played = self.parity(state, mover_plan, counts)
                    events = played[0][1]["events"]
                    kinds = [next(iter(k for k in ("opportunity_attack", "move", "target_id")
                                       if k in e), "strike" if "attacker" in e else None)
                             for e in events]
                    self.assertEqual(kinds[:2], ["opportunity_attack", "strike"])
                    strike = events[1]
                    if "move" not in kinds:
                        seen["interrupted"].add(seed)
                        self.assertNotIn("target_id", kinds)
                    elif not strike["hit_chassis"]:
                        seen["miss"].add(seed)
                    elif strike.get("defended"):
                        seen["defended"].add(seed)
                    else:
                        seen["hit"].add(seed)
                    if "move" in kinds:
                        self.assertEqual([k for k in kinds if k][:4],
                                         ["opportunity_attack", "strike", "move", "target_id"])
                        move = events[kinds.index("move")]
                        self.assertEqual((move["feet"], move["spent_main"]), (20.0, True))
                        # The main action was spent moving: no second swing.
                        self.assertEqual(kinds.count("strike"), 1)
                    # Closing from outside reach provokes nothing.
                    if len(played) > 1:
                        self.assertFalse(any("opportunity_attack" in e for e in played[1][1]["events"]))
        for kind, seed in (("miss", 0), ("hit", 2), ("defended", 7), ("interrupted", 4)):
            self.assertIn(seed, seen[kind], kind)
        for op in ("attack_roll", "contest", "injury_packet", "location", "critical", "hurt_split",
                   "round_upkeep", "window_choices"):
            self.assertGreater(counts[op], 0, op)

    def test_move_trade_and_steps(self):
        stand = moving(2, standard=["Longsword"])
        stand["actors"][1]["position"] = [20, 0, 0]
        exhausted = moving(2)  # index 1: H2 acts, after H1
        exhausted["index"] = 1
        exhausted["units"][0]["opportunity_left"] = 0
        mobile = moving(2, trace_choices=True)
        mobile["sheets"][0]["feat_checks"] = [dict(name="Mobility", status="pass", sha256="test")]
        sturdy = moving(34)
        for u in sturdy["units"]:
            u["native"]["hp"] = 60
        crossing = moving(0)
        crossing["actors"][0]["position"] = [-5, 4, 0]
        cases = {
            "standard": (stand, [{"move": [15, 0, 0], "main": "Longsword"}]),
            "step": (moving(2), [{"move": [3, 4, 0]}]),
            "withdraw": (moving(2), [{"move": [-20, 0, 0], "withdraw": True}]),
            "withdraw alone": (moving(2), [{"withdraw": "x"}]),
            "exhausted": (exhausted, [{"move": [25, 0, 0]}]),
            "mobility": (mobile, [{"move": [-20, 0, 0]}]),
            "incapacitated": (sturdy, [{"move": [-20, 0, 0]}]),
            "crossing": (crossing, [{"move": [15, 4, 0]}]),
        }
        for name, (state, plans) in cases.items():
            with self.subTest(name):
                played = self.parity(state, scripted(plans), limit=4)
                events = played[0][1]["events"]
                moves = [e for e in events if "move" in e]
                aoo = [e for e in events if "opportunity_attack" in e]
                swings = [e for e in events if e.get("ability") == "Longsword"]
                if name == "standard":
                    self.assertEqual(moves[0]["spent_main"], False)
                    self.assertEqual(len(swings), 1)
                elif name == "step":
                    self.assertEqual((moves[0]["feet"], aoo), (5.0, []))
                    self.assertEqual(len(swings), 1)
                elif name == "withdraw":
                    self.assertEqual((moves[0]["withdrawal"], moves[0]["spent_main"], aoo, swings),
                                     (True, True, [], []))
                elif name == "withdraw alone":
                    self.assertEqual((moves, len(swings)), ([], 1))
                elif name == "exhausted":
                    self.assertEqual((played[0][1]["id"], aoo, len(moves)), ("H2", [], 1))
                elif name == "mobility":
                    strike = events[events.index(aoo[0]) + 1]
                    self.assertEqual(strike["mobility"], {"bonus": 4, "source": "test"})
                    self.assertEqual(strike["target_ac"], state["units"][0]["native"]["ac"] + 4)
                elif name == "incapacitated":
                    after = played[0][0]
                    self.assertEqual(moves, [])
                    self.assertTrue(after["units"][0]["native"]["incapacitated"])
                    self.assertGreater(after["units"][0]["native"]["hp"], 0)
                    self.assertEqual(after["actors"][0]["position"], [0, 0, 0])
                elif name == "crossing":
                    self.assertEqual(aoo[0]["origin"], [8.0, 4.0, 0.0])
                    self.assertEqual(played[0][0]["actors"][0]["position"], [15, 4, 0])

    def test_casting_with_mobility_matches(self):
        state = caster_duel(12, trace_choices=True)
        state["sheets"][0]["feat_checks"] = [dict(name="Mobility", status="pass", sha256="m")]
        state = retained(state, CASTING)
        reference = turns(r.step, copy.deepcopy(state), CASTING)
        with self.native():
            played = turns(bridge.turn, copy.deepcopy(state), CASTING)
        for (a, la), (b, lb) in zip(reference, played):
            self.assertEqual(dumps(la), dumps(lb))
            self.assertEqual(dumps(a), dumps(b))
        self.assertTrue(any(e.get("mobility") == {"bonus": 4, "source": "m"}
                            for _, log in played for e in log["events"]))

    def test_refused_movement_spends_nothing(self):
        base = moving(2)
        lame = moving(2)
        lame["units"][0]["native"]["crippled"] = ["Right Leg"]
        away = [-20, 0, 0]
        cases = [
            (base, {"move": [0, 0, 5]}, "unavailable movement", False),
            (base, {"move": [-200, 0, 0]}, "movement exceeds speed", False),
            (base, {"move": [-70, 0, 0], "withdraw": True}, "movement exceeds speed", False),
            (base, {"move": away, "withdraw": 1}, "movement mode flag", False),
            (base, {"move": away, "withdraw": True, "main": "Longsword"}, "full-round movement", False),
            (base, {"move": away, "withdraw": True, "main": None}, "full-round movement", False),
            (lame, {"move": away, "withdraw": True}, "impaired movement mode", False),
            (base, {"move": away, "main": "Longsword"}, "action requires stationary turn", True),
            (base, {"move": away, "main": None}, "action requires stationary turn", True),
            (base, {"move": away, "target": "H9"}, "target unavailable", True),
            (opening(0), {"move": [5, 0, 0]}, "unavailable movement", False),
        ]
        for state, plan, why, drawn in cases:
            state = taped(state, scripted([{"move": away}]), 2) if "tape" not in state else state
            with self.subTest(plan=plan, why=why):
                expected = refusal(r.step, state, plan)
                self.assertEqual(expected, (why, True))
                with self.native():
                    self.assertEqual(refusal(bridge.turn, state, plan), expected)
                a, _ = cl.attempt(copy.deepcopy(state), plan, 0)
                with self.native():
                    b, _ = cl.attempt(copy.deepcopy(state), plan, 0, bridge.turn)
                self.assertIsNone(difference(a, b), plan)
                self.assertEqual((b["kind"], b["dice_consumed"]), ("rejected", 0))
                self.assertTrue(b["committed_state_unchanged"])
                self.assertEqual(bool(b["dice_drawn_in_discarded_copy"]), drawn)

    def test_retained_movement_log_comes_from_kernel_events(self):
        stem = "duel-move-2"
        title = cl.SAMPLES[stem][0]
        committed = json.loads((COMBAT_LOG / f"{stem}.trace.json").read_text(encoding="utf8"))
        state = cl.duel_state(committed["setup"])
        state["tape"], state["cursor"] = [list(f) for f in committed["tape"]], 0
        with self.native():
            trace, final, initial = cl.record(state, cl.duel_move_planner,
                                              setup=dict(committed["setup"]),
                                              step=bridge.turn, retained=True)
            check = cl.replay(committed, cl.duel_state(committed["setup"]), step=bridge.turn)
        self.assertFalse(check["diverged"], check)
        self.assertEqual(final["cursor"], len(committed["tape"]))
        strip = lambda s: {k: v for k, v in s.items() if k not in ("tape", "cursor")}  # noqa: E731
        trace["initial_sha256"] = cl.digest(strip(initial))
        trace["final_sha256"] = cl.digest(strip(final))
        trace["provenance"] = committed["provenance"]
        self.assertIsNone(difference(committed, trace))
        kinds = collections.Counter(a["kind"] for a in trace["attempts"])
        self.assertEqual(kinds["rejected"], 2)
        command = f"python scripts/combat_log.py verify migration/combat_log/{stem}.trace.json"
        rendered = cl.markdown(trace, title, command)
        self.assertEqual(rendered, (COMBAT_LOG / f"{stem}.md").read_text(encoding="utf8"))
        for text in (
            "takes an attack of opportunity with Longsword (H2: move more than 5 feet)",
            "moves [5, 0, 0] → [25, 0, 0] (20.0 ft)",
            "unavailable movement",
            "action requires stationary turn",
            "Dice consumed from the tape: 0",
        ):
            self.assertIn(text, rendered)

    def test_movement_outside_the_slice_is_explicit(self):
        base = taped(moving(2), scripted([{"move": [-20, 0, 0]}]), 2)
        by_form = copy.deepcopy(base)
        by_form["actors"][1]["opportunity"] = {"*": "Missing"}
        ranged = copy.deepcopy(base)
        ranged["sheets"][1]["rules"]["Longsword"]["effects"][0]["ranged"] = True
        receipt = copy.deepcopy(base)
        receipt["sheets"][0]["feat_checks"] = [dict(name="Mobility", status="pass")]
        cases = [
            (base, {"toward": [-20, 0, 0]}, "declaration toward"),
            (base, {"move": [1, 2]}, "route point other than three numbers"),
            (base, {"move": None}, "route point other than three numbers"),
            (by_form, {}, "opportunity rule"),
            (ranged, {}, "opportunity rule"),
            (receipt, {"move": [-20, 0, 0]}, "Mobility receipt"),
        ]
        with self.native():
            for s, plan, why in cases:
                with self.subTest(why=why), self.assertRaises(bridge.Unsupported) as caught:
                    cl.attempt(copy.deepcopy(s), plan, 0, bridge.turn)
                self.assertIn(why, str(caught.exception))


# ---------------------------------------------------------------- injury and expiry

def modifier(stat, value, group, until, expiry):
    return dict(stat=stat, value=value, group=group, until=until, expiry=expiry)


def sword(state, k):
    return state["sheets"][k]["rules"]["Longsword"]


def with_mods(s):
    s["units"][0]["mods"] = [modifier("accuracy", 2, "test.aim", "end", 2),
                             modifier("ac", -1, "test.open", "start", 1)]
    s["units"][1]["mods"] = [modifier("defense", -2, "test.shaken", "start", 2),
                             modifier("bonus", 1, "test.edge", "encounter", 0)]


def halted(s):
    s["units"][0]["mods"] = [modifier("skip", 1, "test.halt", "end", 1)]
    s["units"][1]["mods"] = [modifier("forgo_turn", 1, "test.wait", "start", 2)]


def defender_skips(s):
    s["units"][1]["mods"] = [modifier("skip", 1, "test.halt", "end", 99)]


def round_pool(s):
    for k in range(2):
        s["sheets"][k]["card"]["pools"] = {"grit": {"max": 1, "reset": "round"}}
        sword(s, k).update(cost={"grit": 1}, cooldown=1)
        s["units"][k]["left"] = {"grit": 1}


def turn_pool(s):
    for k in range(2):
        s["sheets"][k]["card"]["pools"] = {"grit": {"max": 1, "reset": "turn"},
                                          "spare": {"max": 2, "regen": 1, "current": 0}}
        sword(s, k)["cost"] = {"grit": 1, "spare": 1}
        s["units"][k]["left"] = {"grit": 1, "spare": 0}


def prepared(s):
    for k in range(2):
        sword(s, k)["prepared"] = True


def subduing(packets, hp):
    def variant(s):
        for k in range(2):
            sword(s, k)["effects"][0]["nonlethal_packets"] = list(packets)
            s["units"][k]["native"].update(hp=hp, max_hp=hp)
    return variant


def staggered(standard):
    def variant(s):
        for k in range(2):
            s["units"][k]["native"]["nonlethal"] = s["units"][k]["native"]["hp"]
            if standard:
                s["actors"][k]["standard"] = ["Longsword"]
    return variant


def guard(immune):
    def variant(s):
        for k in range(2):
            s["sheets"][k]["card"]["forms"] = {
                "guard": {"recovery": 2, "defense": 11, "critical_immune": immune}}
            s["sheets"][k]["card"]["initial_form"] = "guard"
            s["units"][k]["form"] = "guard"
            s["units"][k]["native"].update(hp=24, max_hp=24)
    return variant


# Deterministic edits of the duel opening. Some never end (a creature that
# cannot act, or heals faster than it is hurt), so fights stop after LIMIT turns.
INJURY = {
    "mods": with_mods,
    "halt": halted,
    "defender-skip": defender_skips,
    "round-pool": round_pool,
    "turn-pool": turn_pool,
    "prepared": prepared,
    "subdue": subduing(["base", "fury"], 20),
    "subdue-base": subduing(["base"], 12),
    "staggered": staggered(False),
    "staggered-standard": staggered(True),
    "guard": guard(False),
    "guard-immune": guard(True),
    "guard-shaken": lambda s: (guard(False)(s), with_mods(s)),
}
LIMIT = 30


def injured(variant, seed, trace_choices=False, choose=lambda s, done: {}):
    state = cl.duel_state(dict(seed=seed, trace_choices=trace_choices))
    INJURY[variant](state)
    return taped(state, choose, LIMIT)


def strikes(log):
    return [e for e in log["events"] if "attacker" in e]


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelInjury(unittest.TestCase):
    """Injury and expiry on the kernel turn: active modifiers and their
    start/end expiry, lost turns to an active effect, cooldowns, prepared
    abilities and pool upkeep, the nonlethal track (staggered, unconscious),
    and form recovery at round upkeep."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def native(self):
        return bridge.native(self.exe, "replay")

    def parity(self, state, choose=lambda s, done: {}, counts=None):
        reference = drive(r.step, copy.deepcopy(state), choose, LIMIT)
        with self.native():
            native = drive(lambda s, p: bridge.turn(s, p, counts), copy.deepcopy(state), choose, LIMIT)
        self.assertEqual(len(reference), len(native))
        for (a, la), (b, lb) in zip(reference, native):
            self.assertEqual(dumps(la), dumps(lb))
            self.assertEqual(dumps(a), dumps(b))
        self.assertEqual(native[-1][0]["cursor"], len(state["tape"]))
        return native

    def test_injury_and_expiry_turns_match_the_reference(self):
        counts = collections.Counter()
        fights = {}
        for variant in INJURY:
            for seed in SEEDS:
                for trace_choices in (False, True):
                    with self.subTest(variant=variant, seed=seed, trace_choices=trace_choices):
                        state = injured(variant, seed, trace_choices)
                        fights[variant, seed, trace_choices] = self.parity(state, counts=counts)
        for op in ("expire", "ability_availability", "commit_ability", "nonlethal_condition",
                   "round_upkeep", "turn_upkeep", "injury_packet", "gate", "target"):
            self.assertGreater(counts[op], 0, op)
        logs = lambda v: [log for (name, _, _), f in fights.items() if name == v for _, log in f]  # noqa: E731
        states = lambda v: [[s for s, _ in f] for (name, _, _), f in fights.items() if name == v]  # noqa: E731
        # Round recovery from the guard form, as its own event.
        self.assertTrue(any("recovery" in e for log in logs("guard") for e in log["events"]))
        # The Parry offered is the form's rating; an active defense modifier
        # moves only the target, as in the reference (abilities.Turn rating).
        parries = [e for log in logs("guard-shaken") for e in strikes(log)
                   if e.get("active_defense") == "Parry"]
        offered = {e["defense_options"]["parry"] for e in parries if "defense_options" in e}
        self.assertEqual(offered, {11})
        self.assertIn(9, {e["defense_target"] for e in parries})
        # Nonlethal packets, including Fury, and a knock-out that ends the duel.
        self.assertTrue(any("nonlethal_damage" in e for log in logs("subdue") for e in strikes(log)))
        self.assertTrue(any("fury" in e and "nonlethal_damage" in e
                            for log in logs("subdue") for e in strikes(log)))
        knocked_out = [f[-1] for f in states("subdue") if f[-1]["winner"] is not None]
        self.assertTrue(knocked_out)
        for s in knocked_out:
            loser = next(k for k, a in enumerate(s["actors"]) if a["team"] != s["winner"])
            native = s["units"][loser]["native"]
            self.assertGreater(native["hp"], 0)
            self.assertGreater(native["nonlethal"], native["hp"])
        # Modifiers expire at their boundary; encounter-long ones stay.
        lasting = [f for f in states("mods") if len(f) >= 4]
        self.assertTrue(lasting)
        for f in lasting:
            self.assertEqual([m["group"] for m in f[-1]["units"][0]["mods"]], [])
            self.assertEqual([m["group"] for m in f[-1]["units"][1]["mods"]], ["test.edge"])
        # A cooldown is set by use and lapses; a prepared ability is spent once.
        cool = [s["units"][0]["cool"].get("Longsword") for f in states("round-pool") for s in f]
        self.assertIn(3, cool)
        self.assertIn(5, cool)  # used again once the first cooldown lapsed
        self.assertTrue(any(e.get("rejected") == {"Longsword": "spent or cooling down"}
                            for log in logs("round-pool") for e in log["events"]))
        self.assertTrue(all(f[-1]["units"][k]["spent"] in ([], ["Longsword"])
                            for f in states("prepared") for k in range(2)))
        self.assertTrue(any(f[-1]["units"][0]["spent"] == ["Longsword"] for f in states("prepared")))
        # A staggered creature without a standard action cannot attack at all.
        self.assertFalse(any(strikes(log) for log in logs("staggered")))
        self.assertTrue(any(strikes(log) for log in logs("staggered-standard")))

    def test_staggered_movement_matches(self):
        # A staggered mover with a standard action spends it on the move.
        counts = collections.Counter()
        for seed in range(8):
            state = moving(seed, standard=["Longsword"])
            staggered(False)(state)
            state = taped(state, mover_plan, LIMIT)
            with self.subTest(seed=seed):
                self.parity(state, mover_plan, counts)
        self.assertGreater(counts["nonlethal_condition"], 0)

    def test_lost_turn_to_active_effect(self):
        state = injured("halt", 0, trace_choices=True)
        for plan in ({}, {"main": "Javelin"}, {"target": "H9"}):
            a = r.step(copy.deepcopy(state), plan)
            with self.native():
                b = bridge.turn(copy.deepcopy(state), plan)
            self.assertEqual(dumps(a), dumps(b), plan)
            self.assertTrue(b[1]["skipped"])
            suppression = [e for e in b[1]["events"] if "turn_suppression" in e]
            self.assertEqual([e["turn_suppression"] for e in suppression], [["test.halt"]])
            # The skip ends with the turn it suppressed.
            self.assertEqual(b[0]["units"][0]["mods"], [])
        expected = refusal(r.step, state, {"power_attack": 1})
        with self.native():
            self.assertEqual(refusal(bridge.turn, state, {"power_attack": 1}), expected)
        self.assertEqual(expected, ("cannot declare Power Attack on a lost turn", True))
        # The second hobgoblin forgoes its own first turn too.
        after = r.step(copy.deepcopy(state), {})[0]
        a = r.step(copy.deepcopy(after), {})
        with self.native():
            b = bridge.turn(copy.deepcopy(after), {})
        self.assertEqual(dumps(a), dumps(b))
        self.assertEqual([e["turn_suppression"] for e in b[1]["events"] if "turn_suppression" in e],
                         [["test.wait"]])

    def test_refused_injury_declarations_spend_nothing(self):
        cooling = injured("round-pool", 0)
        cooling["units"][0]["cool"] = {"Longsword": 2}
        empty = injured("round-pool", 0)
        empty["sheets"][0]["card"]["pools"]["grit"]["reset"] = "manual"
        empty["units"][0]["left"] = {"grit": 0}
        spent = injured("prepared", 0)
        spent["units"][0]["spent"] = ["Longsword"]
        dazed = injured("staggered", 0)
        mover = cl.duel_state(dict(seed=0, speed=30, standard=["Longsword"]))
        staggered(False)(mover)
        mover["tape"], mover["cursor"] = [], 0
        cases = [
            (cooling, {"main": "Longsword"}, "illegal main action Longsword (spent or cooling down)"),
            (empty, {"main": "Longsword"}, "illegal main action Longsword (insufficient resources)"),
            (spent, {"main": "Longsword"}, "illegal main action Longsword (spent or cooling down)"),
            (dazed, {"main": "Longsword"},
             "illegal main action Longsword (staggered: one move or standard action)"),
            (mover, {"move": [-10, 0, 0], "main": "Longsword"}, "staggered: move already spent"),
            (mover, {"move": [-10, 0, 0], "withdraw": True}, "staggered: full-round movement"),
        ]
        for state, plan, why in cases:
            with self.subTest(why=why):
                expected = refusal(r.step, state, plan)
                with self.native():
                    actual = refusal(bridge.turn, state, plan)
                self.assertEqual(expected, (why, True))
                self.assertEqual(actual, expected)
                a, _ = cl.attempt(copy.deepcopy(state), plan, 0)
                with self.native():
                    b, _ = cl.attempt(copy.deepcopy(state), plan, 0, bridge.turn)
                self.assertIsNone(difference(a, b))
                self.assertEqual((b["kind"], b["dice_consumed"]), ("rejected", 0))
                self.assertTrue(b["committed_state_unchanged"])

    def test_wounds_trace_from_kernel_events(self):
        title = cl.SAMPLES["duel-wounds-0"][0]
        path = COMBAT_LOG / "duel-wounds-0.trace.json"
        committed = json.loads(path.read_text(encoding="utf8"))
        state = cl.duel_state(committed["setup"])
        state["tape"], state["cursor"] = [list(f) for f in committed["tape"]], 0
        counts = collections.Counter()
        with self.native():
            trace, final, initial = cl.record(
                state, cl.duel_planner, setup=dict(committed["setup"]),
                step=lambda s, p: bridge.turn(s, p, counts), retained=True)
            check = cl.replay(committed, cl.duel_state(committed["setup"]), step=bridge.turn)
        self.assertFalse(check["diverged"], check)
        self.assertEqual(final["cursor"], len(committed["tape"]))
        strip = lambda s: {k: v for k, v in s.items() if k not in ("tape", "cursor")}  # noqa: E731
        trace["initial_sha256"] = cl.digest(strip(initial))
        trace["final_sha256"] = cl.digest(strip(final))
        trace["provenance"] = committed["provenance"]
        self.assertIsNone(difference(committed, trace))
        command = "python scripts/combat_log.py verify migration/combat_log/duel-wounds-0.trace.json"
        rendered = cl.markdown(trace, title, command)
        self.assertEqual(rendered, (COMBAT_LOG / "duel-wounds-0.md").read_text(encoding="utf8"))
        self.assertIn("recovery 2", rendered)
        self.assertIn("nonlethal", rendered)
        self.assertIn("spends grit 1", rendered)
        self.assertIn("test.aim", rendered)
        # The subdued hobgoblin is down but alive.
        loser = final["units"][1]["native"]
        self.assertEqual(final["winner"], "a")
        self.assertGreater(loser["nonlethal"], loser["hp"])
        for op in ("expire", "nonlethal_condition", "commit_ability", "round_upkeep"):
            self.assertGreater(counts[op], 0, op)

    def test_injury_steps_outside_the_slice_are_explicit(self):
        base = injured("mods", 0)

        def edit(change):
            s = copy.deepcopy(base)
            change(s)
            return s

        def unit(**kw):
            return lambda s: s["units"][0].update(kw)

        def mod(**kw):
            return lambda s: s["units"][0]["mods"].append(dict(modifier("accuracy", 1, "x", "end", 1), **kw))

        def card(key, value):
            return lambda s: s["sheets"][0]["card"].__setitem__(key, value)

        def form(record):
            return lambda s: (s["sheets"][0]["card"].__setitem__("forms", {"guard": record}),
                              s["units"][0].__setitem__("form", "guard"))

        cases = [
            # Statuses are names; any other value is outside the slice.
            (unit(statuses=[5]), "statuses"),
            (unit(fatigue=-1), "fatigue"),
            (lambda s: s.__setitem__("stun_duration", "later"), "stun duration"),
            (mod(stat="invisible"), "modifier stat invisible"),
            (mod(stat="speed"), "modifier stat speed"),
            (mod(group="faerie fire", stat="ac"), "modifier group faerie fire"),
            (lambda s: s["units"][0]["mods"].append({"stat": "ac", "value": 1}), "modifier record"),
            (unit(spent="Longsword"), "spent abilities"),
            (unit(cool={"Longsword": "soon"}), "cooldowns"),
            (unit(left={"grit": 1}), "pool balances"),
            (card("lethal_triggers", {"x": {"pool": "none"}}), "card record"),
            (card("survival_pool", "none"), "card record"),
            (card("dodge", "8"), "card record"),
            (card("flanking", 2), "card key flanking"),
            (form({"dodge": "9"}), "form numbers"),
            (form({"stance": 1}), "form key stance"),
            (form({"recovery": "2"}), "form numbers"),
            (lambda s: sword(s, 0).__setitem__("living_self", 1), "rule flag living_self on Longsword"),
            (lambda s: sword(s, 0).__setitem__("requires", ["Nothing"]), "rule requires on Longsword"),
            (lambda s: sword(s, 0).__setitem__("requires", ["Longsword"]), "rule requires on Longsword"),
            (lambda s: sword(s, 0).__setitem__("cooldown", -1), "cooldown on Longsword"),
            (lambda s: sword(s, 0)["effects"][0].__setitem__("nonlethal_packets", ["fury"]),
             "nonlethal packets on Longsword"),
            (lambda s: s["units"][0]["native"].__setitem__("nonlethal", -1), "nonlethal damage"),
            (lambda s: s["actors"][0].__setitem__("regeneration", -1), "actor regeneration"),
            (lambda s: sword(s, 0).__setitem__("melee_attack_action", 1), "rule flag melee_attack_action on Longsword"),
            (lambda s: s.__setitem__("dropped", {s["actors"][0]["id"]: {"no such form": [0, 0, 0]}}), "dropped items"),
        ]
        with self.native():
            for change, why in cases:
                with self.subTest(why=why), self.assertRaises(bridge.Unsupported) as caught:
                    cl.attempt(edit(change), {}, 0, bridge.turn)
                self.assertIn(why, str(caught.exception))


if __name__ == "__main__":
    unittest.main()


def replay_card(name, hp, maximum=None, **extra):
    """examples/roster/replay.card, with the touch AC the kernel reads."""
    sys.path.insert(0, str(ROOT / "examples" / "roster"))
    import replay
    return replay.card(name, hp, maximum, touch=10, **extra)


def arrival_fixture(arrival=None, extra=None):
    """Two on one side, a flyer on the other with an exit point (no dice in
    an exit; the strikes are recorded on a tape first)."""
    reports = [
        replay_card(x, 40, abilities={"pulse": dict(time="main", effects=[dict(op="energy", kind="light", value=7, target="other")]),
                                      **(extra or {})})
        for x in ("Primary", "Second", "Visitor")
    ]
    people = [
        dict(id="primary", team="pair", position=[0, 0, 0], speed=20),
        dict(id="second", team="pair", position=[0, 5, 0], speed=20),
        dict(id="visitor", team="other", position=[0, 0, 5], fly=20, exit=[0, 0, 25.0]),
    ]
    if arrival:
        people[2]["arrival"] = arrival
    state = r.start(reports, people, 4, True)
    state["order"] = [0, 1, 2]
    return state


def with_tape(state, plans):
    """state with the reference's dice for these turns on its tape."""
    sim, dice = copy.deepcopy(state), []
    for plan in plans:
        if sim["winner"] is not None:
            break
        sim, log = r.step(sim, plan)
        dice += log["dice"]
    state = copy.deepcopy(state)
    state["tape"], state["cursor"] = [list(f) for f in dice], 0
    return state


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelArrivalExit(unittest.TestCase):
    """roster arrival, exit and escape: a late arrival takes no turn, does not
    threaten and is not a target until its round, yet still holds its side; an
    actor at its exit point leaves, spends main, and no longer counts."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, plans):
        reference = turns(r.step, copy.deepcopy(state), plans)
        with bridge.native(self.exe, "replay"):
            native = turns(bridge.turn, copy.deepcopy(state), plans)
        self.assertEqual(len(reference), len(native))
        for (a, la), (b, lb) in zip(reference, native):
            self.assertEqual(dumps(la), dumps(lb))
            self.assertEqual(dumps(a), dumps(b))
        return native

    def test_exit_matches_the_reference(self):
        state = arrival_fixture()
        state["order"] = [2, 0, 1]
        state = with_tape(state, [{"move": [0, 0, 25], "exit": True}])
        played = self.parity(state, [{"move": [0, 0, 25], "exit": True}])
        after, log = played[0]
        self.assertEqual((after["escaped"], after["winner"]), (["visitor"], "pair"))
        self.assertIn({"escaped": "visitor"}, log["events"])

    def test_exit_refusals_match_the_reference(self):
        state = with_tape(arrival_fixture(), [])
        state["order"] = [2, 0, 1]
        for plan, reason in [
            ({"exit": True}, "exit point not reached"),
            ({"move": [0, 0, 25], "exit": True, "main": "pass"}, "exit ends this turn"),
            ({"move": [0, 0, 25], "exit": True, "target": "primary"}, "exit ends this turn"),
            ({"move": [0, 0, 25], "exit": True, "ready": {"action": "pulse", "against": "primary", "when": "attacks"}},
             "Ready spends main"),
        ]:
            with self.subTest(plan=plan):
                expected, _ = refusal(r.step, copy.deepcopy(state), plan)
                with bridge.native(self.exe, "replay"):
                    actual, unchanged = refusal(bridge.turn, copy.deepcopy(state), plan)
                self.assertEqual(expected, reason)
                self.assertEqual(actual, reason)
                self.assertTrue(unchanged)

    def test_late_arrival_matches_the_reference(self):
        plans = [{}] * 21
        state = with_tape(arrival_fixture(arrival=3), plans)
        played = self.parity(state, plans)
        absent = [log for _, log in played if log.get("absent")]
        self.assertEqual([log["round"] for log in absent], [1, 2])
        self.assertEqual(next(log["round"] for _, log in played if log["id"] == "visitor" and not log.get("absent")), 3)
        self.assertEqual(played[-1][0]["cursor"], len(state["tape"]))

    def test_withdrawal_excerpt_matches_the_reference(self):
        origin = [1.4151353070226982, 508.3111705492873, 50.80068676914135]
        dest = [1.4151353070226982, 608.3111705492872, 50.80068676914135]
        people = [
            dict(id="Arik", team="Arik", position=[0, 0, 0]),
            dict(id="Force", team="Force", position=[0, 0, 0]),
            dict(id="Arauthator", team="Arauthator", arrival=7, position=origin, fly=100, exit=dest),
        ]
        state = r.start([replay_card("Arik", 196), replay_card("Force", 1, 877), replay_card("Arauthator", 313)],
                        people, 0, True)
        state.update(order=[0, 1, 2], index=38)
        state["units"][1]["native"]["hp"] = -12
        state = with_tape(state, [dict(move=dest, exit=True)])
        after, log = self.parity(state, [dict(move=dest, exit=True)])[0]
        self.assertEqual((after["escaped"], after["winner"], log["round"]), (["Arauthator"], "Arik", 13))

    def test_escaped_state_is_validated(self):
        state = with_tape(arrival_fixture(), [])
        for escaped, ok in ((["visitor"], True), (["nobody"], False), (["visitor", "visitor"], False), ([1], False)):
            with self.subTest(escaped=escaped), bridge.native(self.exe, "replay"):
                s = dict(copy.deepcopy(state), escaped=escaped, order=[0, 1, 2])
                try:
                    bridge.turn(s, {})
                    reason = None
                except bridge.Unsupported as exc:
                    reason = str(exc)
                except ValueError:
                    reason = None
                self.assertEqual(reason is None, ok, reason)


def shared_fixture():
    """roster's shared body: the aspect spends the primary's hit points and
    daily pool; the visitor strikes either."""
    reports = [
        replay_card(x, 40, pools={"daily": {"max": 2}}, abilities={
            "pulse": dict(time="main", cost={"daily": 1},
                          effects=[dict(op="energy", kind="light", value=7, target="other")])})
        for x in ("Primary", "Aspect", "Visitor")
    ]
    people = [
        dict(id="primary", team="pair", position=[0, 0, 0], speed=20),
        dict(id="aspect", team="pair", position=[0, 5, 0], shared_hp="primary", shared_pools={"daily": "primary"}),
        dict(id="visitor", team="other", position=[0, 0, 5], fly=20),
    ]
    state = r.start(reports, people, 4, True)
    state["order"] = [0, 1, 2]
    return state


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelSharedBody(unittest.TestCase):
    """roster shared_hp and shared_pools: bodies on one hit-point track and
    one pool balance, written back to each sharer at the end of every turn."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    parity = KernelArrivalExit.parity

    def test_shared_track_matches_the_reference(self):
        for target in ("primary", "aspect"):
            plans = [{}, {}, {"target": target}] * 6
            state = with_tape(shared_fixture(), plans)
            with self.subTest(target=target):
                played = self.parity(state, plans)
                after = played[2][0]
                self.assertEqual([u["native"]["hp"] for u in after["units"]], [33, 33, 26])
                self.assertEqual([u["left"]["daily"] for u in played[1][0]["units"]], [0, 0, 2])

    def test_volley_excerpt_matches_the_reference(self):
        effects = [
            dict(op="profile", ranged=True, max_range=160, accuracy=b, deceptive=-8, dice="8d6", bonus=11,
                 riders=[dict(kind="electricity", value="6d6")])
            for b in (22, 20, 20)
        ]
        reports = [replay_card("Arik", 270), replay_card("Retsu", 211, 295, ac=22, dodge=12),
                   replay_card("Aspect", 270, abilities={"Arsenal": dict(time="main", effects=effects)})]
        actors = [
            dict(id="Arik", team="shared", position=[5, 0, 0]),
            dict(id="Retsu", team="opposition", position=[10, 0, 0]),
            dict(id="Aspect", team="shared", position=[0, 0, 0], speed=5, shared_hp="Arik"),
        ]
        state = r.start(reports, actors, 0, True)
        state.update(order=[0, 1, 2], index=26,
                     tape=json.loads((ROOT / "examples" / "roster" / "round9.json").read_text()), cursor=0)
        after, log = self.parity(state, [dict(move=[0, 5, 0], target="Retsu", main="Arsenal")])[0]
        self.assertEqual([e["damage_dealt"] for e in log["events"] if "damage_dealt" in e], [62, 98, 53])
        self.assertEqual([u["native"]["hp"] for u in after["units"]], [270, -2, 270])

    def test_shared_records_are_validated(self):
        base = with_tape(shared_fixture(), [])
        cases = [
            (lambda s: s["actors"][1].__setitem__("shared_hp", "nobody"), "shared HP owner"),
            (lambda s: s["actors"][1].__setitem__("shared_hp", "visitor"), "invalid HP owner"),
            (lambda s: s["units"][1]["native"].__setitem__("hp", 39), "shared HP totals differ"),
            (lambda s: s["actors"][1].__setitem__("shared_pools", {"daily": "visitor"}), "invalid pool owner"),
            (lambda s: s["units"][1]["left"].__setitem__("daily", 1), "shared pool balances differ"),
        ]
        for change, reason in cases:
            with self.subTest(reason=reason), bridge.native(self.exe, "replay"):
                s = copy.deepcopy(base)
                change(s)
                with self.assertRaises(bridge.Unsupported) as cm:
                    bridge.turn(s, {})
                self.assertEqual(str(cm.exception), reason)


def aloft(z, policy=None, lapse="start"):
    """The visitor flies only on a borrowed flight that lapses at the
    given boundary of its own turn, z feet above the ground."""
    state = arrival_fixture()
    state["order"] = [2, 0, 1]
    state["actors"][2]["fly"] = 0
    state["actors"][2]["position"] = [0, 0, z]
    state["units"][2]["mods"].append(dict(stat="flight", value=30, group="borrowed wings", until=lapse, expiry=0))
    if policy:
        state["fall_policy"] = policy
    return state


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelLanding(unittest.TestCase):
    """roster.check_landing: a flight that lapses in the air drops the
    creature to the ground below, under the scene's fall policy."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    parity = KernelArrivalExit.parity

    def test_landing_matches_the_reference(self):
        for z, policy, lapse in [(35, "physical_d6", "start"), (35, "safe", "start"), (5, None, "start"),
                                 (35.5, "physical_d6", "end"), (250, "physical_d6", "start")]:
            with self.subTest(z=z, policy=policy, lapse=lapse):
                state = with_tape(aloft(z, policy, lapse), [{}])
                after, log = self.parity(state, [{}])[0]
                fall = next(e for e in log["events"] if "fall" in e)
                self.assertEqual(after["actors"][2]["position"], [0, 0, 0])
                dice = min(20, int(z // 10)) if policy == "physical_d6" else 0
                self.assertEqual((fall["fall"], fall["dice"], fall["policy"]), (z, dice, policy))
                self.assertEqual(len(log["dice"]) > 0, dice > 0)

    def test_landing_without_a_policy_is_refused(self):
        state = with_tape(aloft(35), [])
        expected, _ = refusal(r.step, copy.deepcopy(state), {})
        with bridge.native(self.exe, "replay"):
            actual, unchanged = refusal(bridge.turn, copy.deepcopy(state), {})
        self.assertEqual(expected, "flight lost aloft; select scenario fall_policy physical_d6 or safe")
        self.assertEqual(actual, expected)
        self.assertTrue(unchanged)

    def test_fall_policy_and_ground_rules_are_validated(self):
        for change, reason in [
            (lambda s: s.__setitem__("fall_policy", "soft"), "fall policy"),
            (lambda s: s["actors"][0].__setitem__("requires_ground", {"stomp": "earth"}),
             "requires_ground names an unknown rule"),
        ]:
            with self.subTest(reason=reason), bridge.native(self.exe, "replay"):
                s = with_tape(arrival_fixture(), [])
                change(s)
                with self.assertRaises(bridge.Unsupported) as cm:
                    bridge.turn(s, {})
                self.assertEqual(str(cm.exception), reason)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelRegeneration(unittest.TestCase):
    """roster regeneration: from regen_start, a present creature regains up
    to its rating at the start of each of its turns, capped at its own
    maximum, on whichever hit-point track it uses."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    parity = KernelArrivalExit.parity

    def test_regeneration_matches_the_reference(self):
        for who, start in ((2, 2), (1, 1)):
            state = shared_fixture() if who == 1 else arrival_fixture()
            state["actors"][who]["regeneration"] = 5
            state["actors"][who]["regen_start"] = start
            target = state["actors"][who]["id"]
            plans = [{"target": target}, {"target": target}, {}] * 6 if who == 2 else [{}, {}, {"target": target}] * 6
            state = with_tape(state, plans)
            with self.subTest(who=target):
                played = self.parity(state, plans)
                healed = [e["regeneration"] for _, log in played for e in log["events"] if "regeneration" in e]
                self.assertTrue(healed)
                self.assertGreater(max(healed), 0)
                self.assertEqual(next(log["round"] for _, log in played
                                      if any("regeneration" in e for e in log["events"])), start)

    def test_regeneration_is_validated(self):
        for key, value, reason in (("regeneration", -1, "actor regeneration"), ("regen_start", 0, "actor regen_start")):
            with self.subTest(key=key), bridge.native(self.exe, "replay"):
                s = with_tape(arrival_fixture(), [])
                s["actors"][2][key] = value
                with self.assertRaises(bridge.Unsupported) as cm:
                    bridge.turn(s, {})
                self.assertEqual(str(cm.exception), reason)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelSelfTarget(unittest.TestCase):
    """roster.prepare_action with no visible opponent: a declared main or
    swift targets the actor itself, and only a harmless action in an
    ordinary window is eligible."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    parity = KernelArrivalExit.parity

    def fixture(self):
        state = arrival_fixture(arrival=3, extra={
            "mend": dict(time="main", effects=[dict(op="heal", value=3)]),
            "steady": dict(time="swift", effects=[dict(op="heal", value=1)])})
        state["units"][0]["native"]["hp"] = 30
        return state

    def test_self_action_matches_the_reference(self):
        plans = [{"main": "mend"}, {"main": "mend"}, {}, {"main": "mend"}]
        state = with_tape(self.fixture(), plans)
        played = self.parity(state, plans)
        self.assertEqual(played[0][1]["events"][0]["target_id"], "primary")
        # mend (+3), and the swift steady (+1) fires on its own.
        self.assertEqual(played[0][0]["units"][0]["native"]["hp"], 34)

    def test_hostile_self_action_is_refused_as_the_reference(self):
        state = with_tape(self.fixture(), [])
        for plan in ({"main": "pulse"}, {"target": "visitor"}, {"swift": "mend"}, {"main": "steady"}):
            with self.subTest(plan=plan):
                expected, _ = refusal(r.step, copy.deepcopy(state), plan)
                with bridge.native(self.exe, "replay"):
                    actual, unchanged = refusal(bridge.turn, copy.deepcopy(state), plan)
                self.assertIsNotNone(expected)
                self.assertEqual(actual, expected)
                self.assertTrue(unchanged)
