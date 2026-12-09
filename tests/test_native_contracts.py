"""Milestone 1: native ownership of encounter state, actor identity, random
generation and resume, checked through the release kernel.

Every test drives ``native/target/release/new-path-kernel`` (built with
``--locked --release``) through ``kernel_bridge``. A checkpoint crosses the
boundary as JSON text (``json.dumps`` then ``json.loads``) into a fresh
kernel process.

Holding today:

- ``Resume``: a checkpoint taken after any turn and resumed in a new kernel
  process ends where the uninterrupted run ends, for seeded (tape-less) and
  retained-dice encounters; a Python-run prefix resumes on the kernel and the
  reverse, with the same result.
- ``Identity``: actor ids are stable across turns. Renaming every actor
  consistently changes nothing but the names. Duplicate ids are refused.
- ``Tape``: the cursor advances by exactly the dice each turn draws; a
  checkpoint's cursor is where the next turn starts; an exhausted or
  mismatched tape is refused with the reference's message and position.

- ``Gaps``: the requests that closed the Milestone 1 gaps. Encounter
  creation (``{"start": ...}``: ``roster.start``'s validation, units, the
  ``{seed}/initiative`` roll and the summons placement) answers with the
  reference's state, mapping order included, or its ValueError message, or
  an explicit refusal; running an encounter to its winner is one request;
  a checkpoint carries the format stamp ``new-path-encounter/1``.
"""

import copy
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "examples" / "characters")]
import characters, kernel_bridge as bridge, pit, roster as r  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402
from test_native_summons_roster import taped  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
TURNS = 30
FORMAT = "new-path-encounter/1"


def dumps(x):
    return json.dumps(x, sort_keys=True)


def wire(x):
    """A checkpoint as it crosses the release boundary."""
    return json.loads(json.dumps(x))


def pit_start(seed):
    reports = pit.prepare("measured", "default")
    return r.start(reports, pit.actors(reports, 5), seed, True)


def duel_start(seed):
    hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
    state = r.start([hob, copy.deepcopy(hob)],
                    [dict(id="H1", team="a", position=[0, 0, 0]),
                     dict(id="H2", team="b", position=[5, 0, 0])], seed, scoped=True)
    return taped(state, lambda s: {}, TURNS)


def run(state, turns, step):
    logs = []
    for _ in range(turns):
        if state["winner"] is not None:
            break
        state, log = step(state, {})
        logs.append(log)
    return state, logs


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Contract(unittest.TestCase):
    scope = "simulation"

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel(release=True)

    def native(self, scope=None):
        return bridge.native(self.exe, scope or self.scope)


class Resume(Contract):
    def check(self, start, scope):
        whole, _ = None, None
        with self.native(scope):
            whole, _ = run(start, TURNS, bridge.turn)
        for cut in (1, 4, 9, 17):
            with self.subTest(cut=cut):
                with self.native(scope):
                    head, _ = run(start, cut, bridge.turn)
                with self.native(scope):
                    tail, _ = run(wire(head), TURNS - cut, bridge.turn)
                self.assertEqual(dumps(tail), dumps(whole))

    def test_seeded_checkpoint_resumes_in_a_new_process(self):
        for seed in range(3):
            with self.subTest(seed=seed):
                self.check(pit_start(seed), "simulation")

    def test_retained_dice_checkpoint_resumes_in_a_new_process(self):
        for seed in range(3):
            with self.subTest(seed=seed):
                self.check(duel_start(seed), "replay")

    def test_resume_across_the_python_and_kernel_boundary(self):
        for seed in range(2):
            reference, _ = run(pit_start(seed), TURNS, r.step)
            head, _ = run(pit_start(seed), 10, r.step)
            with self.native():
                tail, _ = run(wire(head), TURNS - 10, bridge.turn)
            self.assertEqual(dumps(tail), dumps(reference))
            with self.native():
                head, _ = run(pit_start(seed), 10, bridge.turn)
            tail, _ = run(wire(head), TURNS - 10, r.step)
            self.assertEqual(dumps(tail), dumps(reference))


class Identity(Contract):
    NAMES = {"Arik": "actor-7f3", "Rilvyr": "actor-19c"}

    @staticmethod
    def rename(x, names):
        text = json.dumps(x)
        for old, new in names.items():
            text = text.replace(json.dumps(old), json.dumps(new))
        return json.loads(text)

    def test_ids_are_stable_across_turns(self):
        state = pit_start(1)
        ids = [x["id"] for x in state["actors"]]
        with self.native():
            for _ in range(TURNS):
                if state["winner"] is not None:
                    break
                state, _ = bridge.turn(state, {})
                self.assertEqual([x["id"] for x in state["actors"]], ids)
                self.assertEqual(len(state["units"]), len(ids))

    def test_a_consistent_rename_changes_only_the_names(self):
        for seed in range(3):
            start = pit_start(seed)
            with self.native():
                a, la = run(start, TURNS, bridge.turn)
                b, lb = run(self.rename(start, self.NAMES), TURNS, bridge.turn)
            self.assertEqual(dumps(self.rename(a, self.NAMES)), dumps(b))
            self.assertEqual(dumps(self.rename(la, self.NAMES)), dumps(lb))

    def test_duplicate_ids_are_refused(self):
        state = pit_start(0)
        state["actors"][1]["id"] = state["actors"][0]["id"]
        with self.native(), self.assertRaisesRegex(bridge.Unsupported, "duplicate actor ids"):
            bridge.turn(state, {})


class Tape(Contract):
    scope = "replay"

    def test_cursor_advances_by_the_dice_each_turn_draws(self):
        start = duel_start(2)
        reference = copy.deepcopy(start)
        reference.pop("tape"), reference.pop("cursor")
        _, logs = run(reference, TURNS, r.step)
        state = start
        with self.native():
            for log in logs:
                before = state["cursor"]
                state, klog = bridge.turn(state, {})
                self.assertEqual(state["cursor"] - before, len(klog["dice"]))
                self.assertEqual(klog["dice"], log["dice"])
                self.assertEqual(state["tape"][before:state["cursor"]], [list(d) for d in log["dice"]])
        self.assertEqual(state["cursor"], len(start["tape"]))

    def test_exhausted_and_mismatched_tapes_name_the_position(self):
        start = duel_start(3)
        with self.native():
            mid, _ = run(start, 3, bridge.turn)
        at = mid["cursor"]
        short = copy.deepcopy(mid)
        short["tape"] = short["tape"][:at]
        wrong = copy.deepcopy(mid)
        wrong["tape"][at] = [wrong["tape"][at][0] + 1, 1]
        for state, reason in [(short, f"retained dice exhausted at {at}"),
                              (wrong, f"retained die mismatch at {at}")]:
            with self.subTest(reason):
                with self.assertRaisesRegex(Exception, reason) as python:
                    r.step(copy.deepcopy(state), {})
                with self.native(), self.assertRaisesRegex(Exception, reason) as native:
                    bridge.turn(copy.deepcopy(state), {})
                self.assertEqual(str(native.exception), str(python.exception))


class Gaps(Contract):
    """Requests the release kernel now answers natively: encounter creation,
    run to the winner and the checkpoint format stamp."""

    def ask(self, request):
        out = subprocess.run([str(self.exe)], input=json.dumps(request) + "\n",
                             capture_output=True, text=True, encoding="utf-8", check=True).stdout
        return json.loads(out)

    def test_native_encounter_creation(self):
        """{"version": 1, "scope", "start": {reports, actors, seed, scoped}}
        returns {"state": roster.start(reports, actors, seed, scoped)}."""
        reports = pit.prepare("measured", "default")
        actors = pit.actors(reports, 5)
        reply = self.ask(dict(version=1, scope="simulation",
                              start=dict(reports=reports, actors=actors, seed=4, scoped=True)))
        self.assertEqual(dumps(reply.get("state")), dumps(wire(r.start(reports, actors, 4, True))))

    def test_native_encounter_creation_with_initiative_opening(self):
        """opening="initiative" (roster.start, PH p.137): every unit opens
        flat-footed; a declared flat_footed or an unknown opening is the
        reference's error."""
        reports = pit.prepare("measured", "default")
        for seed in (0, 4, 9):
            actors = pit.actors(reports, 5)
            reply = self.ask(dict(version=1, scope="simulation", start=dict(
                reports=reports, actors=actors, seed=seed, scoped=True, opening="initiative")))
            expected = r.start(reports, actors, seed, True, opening="initiative")
            self.assertTrue(all(u["flat_footed"] for u in expected["units"]))
            self.assertEqual(dumps(reply.get("state")), dumps(wire(expected)))
        actors = pit.actors(reports, 5)
        actors[0]["flat_footed"] = True
        for opening, message in (("initiative", "flat_footed is derived from initiative"),
                                 ("surprise", "opening is declared or initiative")):
            with self.subTest(opening=opening):
                reply = self.ask(dict(version=1, scope="simulation", start=dict(
                    reports=reports, actors=actors, seed=0, scoped=True, opening=opening)))
                self.assertEqual(reply, {"error": message})
                with self.assertRaisesRegex(ValueError, "^" + re.escape(message) + "$"):
                    r.start(reports, actors, 0, True, opening=opening)
        declared = self.ask(dict(version=1, scope="simulation", start=dict(
            reports=reports, actors=actors, seed=0, scoped=True, opening="declared")))
        self.assertEqual(dumps(declared.get("state")), dumps(wire(r.start(reports, actors, 0, True))))

    def created(self, reports, actors, seed, scoped=True, zones=None):
        """The kernel's reply to a start request beside the reference's:
        the state (in the reference's mapping order, not only as sorted
        data), the ValueError message, or an explicit refusal."""
        request = dict(reports=reports, actors=actors, seed=seed, scoped=scoped)
        if zones is not None:
            request["zones"] = zones
        reply = self.ask(dict(version=1, scope="simulation", start=request))
        if "unsupported" in reply:
            return json.dumps(reply), json.dumps(reply)
        try:
            expected = {"state": wire(r.start(copy.deepcopy(reports), copy.deepcopy(actors), seed,
                                              scoped, copy.deepcopy(zones)))}
        except ValueError as error:
            expected = {"error": str(error)}
        return json.dumps(reply), json.dumps(expected)

    def test_encounter_creation_matches_the_reference(self):
        """Pit modes and seeds, and roster scenes beyond the pit: summons,
        larger rosters, the exhibition pair and a terrain scene."""
        import test_native_summons_roster as summons

        for mode in ("measured", "bound"):
            reports = pit.prepare(mode, "default")
            for seed in (0, 1, 7, 12345):
                with self.subTest(mode=mode, seed=seed):
                    got, want = self.created(reports, pit.actors(reports, 5), seed)
                    self.assertNotIn("unsupported", json.loads(got))
                    self.assertEqual(got, want)
        evoker = summons.sheets("evoker", "dire-rat", "dire-rat", "hobgoblin-warrior")
        cast = [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30),
                dict(id="Rat1", team="a", position=[25, 0, 0], summoned_by="Evoker"),
                dict(id="Rat2", team="a", position=[25, 5, 0], summoned_by="Evoker"),
                dict(id="Hob1", team="b", position=[30, 0, 0], speed=30, standard=["Longsword"])]
        hobs = summons.sheets(*["hobgoblin-warrior"] * 5)
        line = [dict(id=f"H{k}", team="ab"[k % 2], position=[5 * (k % 2), 5 * k, 0]) for k in range(5)]
        wall = [dict(min=[-20, 20, -5], max=[20, 25, 5], tags=["solid"]),
                dict(min=[-10, -10, -10], max=[10, 10, 10], radius=10, tags=["dark"], end=3)]
        scenes = {
            "summons": (evoker, cast, None),
            "five hobgoblins": (hobs, line, None),
            "terrain": (hobs[:2], line[:2], wall),
        }
        for name, (reports, actors, zones) in scenes.items():
            for seed in (0, 3):
                with self.subTest(scene=name, seed=seed):
                    got, want = self.created(reports, actors, seed, zones=zones)
                    self.assertEqual(got, want)
        state = summons.exhibition_state(2)
        with self.subTest(scene="exhibition"):
            got, want = self.created(state["sheets"], [dict(id="Arik", team="a", position=[0, 0, 0]),
                                                       dict(id="Rilvyr", team="b", position=[5, 0, 0])], 2)
            self.assertEqual(got, want)

    def test_encounter_creation_errors_and_refusals(self):
        """roster.start's ValueError comes back as {"error"} with its
        message; input the port does not cover is refused, never guessed."""
        reports = pit.prepare("measured", "default")
        cases = [
            ({"speed": 1.5}, {"error": "expected integer 0..100000, got 1.5"}),
            ({"shared_hp": "Nobody"}, {"error": "'Nobody' is not in list"}),
            ({"team": "Arik"}, {"error": "need opposing teams"}),
            ({"sustain": {"Single": {"rounds": 1, "range": 1, "effects": [{"op": "heal"}]}}},
             {"unsupported": "start input missing key value"}),
            ({"team": 3}, {"unsupported": "start value team"}),
        ]
        for patch, expected in cases:
            with self.subTest(patch=patch):
                actors = pit.actors(reports, 5)
                actors[1].update(patch)
                reply = self.ask(dict(version=1, scope="simulation",
                                      start=dict(reports=reports, actors=actors, seed=0, scoped=True)))
                self.assertEqual(reply, expected)
                if "error" in expected:
                    with self.assertRaisesRegex(ValueError, "^" + re.escape(expected["error"]) + "$"):
                        r.start(reports, actors, 0, True)
        actors = pit.actors(reports, 5)
        del actors[1]["position"]
        reply = self.ask(dict(version=1, scope="simulation",
                              start=dict(reports=reports, actors=actors, seed=0, scoped=True)))
        self.assertEqual(reply, {"unsupported": "start input missing key position"})
        with self.assertRaises(KeyError):
            r.start(reports, actors, 0, True)
        # abilities.unit builds "unresolved sheet " + str(report["errors"])
        # before it checks "ready": a ready sheet without errors still stops
        # the reference, so the kernel refuses it rather than answer.
        actors = pit.actors(reports, 5)
        bare = copy.deepcopy(reports)
        del bare[0]["errors"]
        reply = self.ask(dict(version=1, scope="simulation",
                              start=dict(reports=bare, actors=actors, seed=0, scoped=True)))
        self.assertEqual(reply, {"unsupported": "start input missing key errors"})
        with self.assertRaises(KeyError):
            r.start(bare, actors, 0, True)

    def test_native_run_to_the_winner(self):
        """{"version": 1, "scope", "run": {state, limit}} returns
        {"state", "logs"}: kernel turns with empty plans until a winner or
        ``limit`` turns, equal to the Python loop over kernel turns."""
        start = pit_start(2)
        with self.native():
            final, logs = run(start, TURNS, bridge.turn)
        reply = self.ask(dict(version=1, scope="simulation", run=dict(state=wire(start), limit=TURNS)))
        self.assertEqual(dumps(reply.get("state")), dumps(final))
        self.assertEqual(dumps(reply.get("logs")), dumps(logs))

    def test_checkpoint_format_stamp(self):
        """A state key ``format`` equal to "new-path-encounter/1" is accepted
        and returned unchanged; any other value is refused as
        "unsupported checkpoint format"."""
        state = pit_start(0)
        state["format"] = FORMAT
        with self.native():
            after, _ = bridge.turn(state, {})
            self.assertEqual(after.get("format"), FORMAT)
            state["format"] = "new-path-encounter/2"
            with self.assertRaisesRegex(bridge.Unsupported, "unsupported checkpoint format"):
                bridge.turn(state, {})


if __name__ == "__main__":
    unittest.main()
