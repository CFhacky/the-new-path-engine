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
        # The kernel draws only from a retained tape, so it records the duel
        # against the committed dice; the digests then omit the tape itself.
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
            (state, {"move": [5, 0, 0]}, "declaration move"),
            (dict(state, zones=[]), {}, "state key zones"),
            ({k: v for k, v in state.items() if k not in ("tape", "cursor")}, {},
             "dice without a retained tape"),
        ]
        # An independent control fixture outside the slice: the evoker roster
        # whose hobgoblin readies an attack against the spell.
        evoker = cl.control_state(dict(seed=7))
        evoker["tape"], evoker["cursor"] = [], 0
        cases.append((evoker, cl.INTERRUPT_PLANS[0][0], "declaration ready"))
        with self.native():
            for s, plan, why in cases:
                with self.subTest(why=why), self.assertRaises(bridge.Unsupported) as caught:
                    cl.attempt(copy.deepcopy(s), plan, 0, bridge.turn)
                self.assertIn(why, str(caught.exception))
        # The Python resolver refuses the move; the kernel does not pretend to.
        self.assertEqual(refusal(r.step, state, {"move": [5, 0, 0]})[0], "unavailable movement")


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
        cases = [(at_cast(7, trace_choices=t), plan, why) for t in (False, True) for plan, why in plans]
        cases += [
            (empty, {"main": "Magic Missile"}, "illegal main action Magic Missile (insufficient resources)"),
            (at_cast(7, gap=40), {"main": "Ray of Frost"}, "illegal main action Ray of Frost (profile range)"),
            (at_cast(7, gap=10), {"main": "Quarterstaff"}, "illegal main action Quarterstaff (profile range)"),
        ]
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
        sheet_rule["sheets"][0]["rules"]["Magic Missile"]["provokes"] = "stand up from prone"
        mobile = copy.deepcopy(base)
        mobile["sheets"][0]["feat_checks"] = [dict(name="Mobility", status="pass", sha256="0")]
        reach = copy.deepcopy(base)
        reach["actors"][1]["reach"] = 10
        source = copy.deepcopy(base)
        source["units"][1]["opportunity_source"] = "x"
        frail = at_cast(7, gap=10)
        frail["units"][1]["native"]["hp"] = 1
        frail["tape"], frail["cursor"] = [[20, 10], [4, 1], [4, 1], [4, 1]], 0
        interrupt = json.loads((COMBAT_LOG / "interrupt-7.trace.json").read_text(encoding="utf8"))
        ready = cl.control_state(interrupt["setup"])
        ready["tape"], ready["cursor"] = [list(f) for f in interrupt["tape"]], 0
        cases = [
            (ready, cl.INTERRUPT_PLANS[0][0], "declaration ready"),
            (base, {"main": "Magic Missile", "move": [5, 0, 0]}, "declaration move"),
            (base, {"main": "Ray of Frost"}, "ranged profile on Ray of Frost"),
            (base, {"main": "Summon Monster I"}, "summoning on Summon Monster I"),
            (dict(base, summons={}), {}, "state key summons"),
            (dict(base, timeline=None), {}, "state key timeline"),
            (reach, {}, "actor key reach"),
            (source, {}, "opportunity source"),
            (mobile, {"main": "Magic Missile"}, "Mobility against an attack of opportunity"),
            (sheet_rule, {}, "provoking action stand up from prone on Magic Missile"),
            (frail, {"main": "Magic Missile"}, "energy drop to zero HP"),
        ]
        with self.native():
            for s, plan, why in cases:
                with self.subTest(why=why), self.assertRaises(bridge.Unsupported) as caught:
                    cl.attempt(copy.deepcopy(s), plan, 0, bridge.turn)
                self.assertIn(why, str(caught.exception))
            # The committed Ready trace cannot be replayed on the kernel: it
            # stops as unsupported, never as a divergence.
            with self.assertRaises(bridge.Unsupported):
                cl.replay(interrupt, cl.control_state(interrupt["setup"]), step=bridge.turn)


if __name__ == "__main__":
    unittest.main()
