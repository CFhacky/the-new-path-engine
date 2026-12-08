"""Dismissing a summoning (PH p.176 "(D) Dismissible").

``Dismiss Summon Monster I`` compiles from the pinned SRD spell text: its
Duration line must end "(D)", its Close range (25 ft + 5 ft per two caster
levels) bounds where the caster may stand, and its verbal component makes
the dismissal verbal. Dismissing is a standard action that does not provoke.
It is manual: the automatic controller never chooses it.

The Python roster is the reference. The kernel turn ports the ``dismiss``
effect: ``Kernel`` replays each Live scene on both, turn by turn, on the same
retained dice, and checks each rejection's reason.

``Receipts`` re-derives the PH pins where the local extraction exists.
"""

import copy
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import abilities, characters, combat_spells, roster as r, sheets, summon_receipt  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
DISMISS = "Dismiss Summon Monster I"


def evoker(level=3, rule="Summon Monster I"):
    base, _ = sheets.read(CONTROLS / "evoker.json")
    patch = {"abilities": {DISMISS: {"transcription": DISMISS, "params": {"level": level, "rule": rule}}}}
    return abilities.validate(sheets.compile_sheet([base], patch))


def encounter(seed=4, rat_at=25, hob_at=30, opportunity=False):
    hob = dict(id="Hob", team="b", position=[hob_at, 0, 0])
    if opportunity:
        hob["opportunity"] = "auto"
    state = r.start(
        [evoker(), characters.compile_files([CONTROLS / "dire-rat.json"]),
         characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])],
        [dict(id="Evoker", team="a", position=[0, 0, 0]),
         dict(id="Rat", team="a", position=[rat_at, 0, 0], summoned_by="Evoker"), hob],
        seed, scoped=True,
    )
    state["order"] = [0, 1, 2]
    state["units"][2]["native"]["hp"] = 1000
    return state


def summoned(state):
    """Cast on round 1 and run to the evoker's round-2 turn, the rat present."""
    state, _ = r.step(state, dict(main="Summon Monster I"))
    for _ in range(3):
        state, _ = r.step(state, {})
    # The casting completed at the start of the evoker's round-2 turn; the
    # next turn is the rat's.
    return state


class Compile(unittest.TestCase):
    def test_rule_from_the_pinned_spell(self):
        report = evoker()
        self.assertTrue(report["ready"], report["errors"])
        self.assertEqual(report["rules"][DISMISS], {
            "time": "main", "manual": True, "verbal": True,
            "effects": [{"op": "dismiss", "rule": "Summon Monster I", "range": 30}],
        })
        self.assertNotIn("provokes", report["rules"][DISMISS])
        receipt = next(x for x in report["spell_sources"] if x["name"] == DISMISS)
        self.assertEqual(receipt["dismissible_sha256"], summon_receipt.pins()["dismissible"])
        self.assertEqual(receipt["sha256"], combat_spells.evidence("Summon Monster I"))

    def test_close_range_by_caster_level(self):
        for level, reach in [(1, 25), (2, 30), (3, 30), (4, 35), (9, 45)]:
            rule, _ = combat_spells.compile_dismissal(DISMISS, level, rule="Summon Monster I")
            self.assertEqual(rule["effects"][0]["range"], reach)

    def test_refusals(self):
        for kwargs, reason in [
            (dict(level=0, rule="Summon Monster I"), "invalid caster level"),
            (dict(level=3, rule=""), "names the summoning rule"),
        ]:
            with self.subTest(**kwargs), self.assertRaisesRegex(ValueError, reason):
                combat_spells.compile_dismissal(DISMISS, **kwargs)
        rows = combat_spells.field_spells.records()
        row = dict(rows["summon monster i"])
        row["text"] = row["text"].replace("Duration: 1 round/level (D)", "Duration: 1 round/level")
        with mock.patch.object(combat_spells.field_spells, "records", return_value={**rows, "summon monster i": row}), \
                mock.patch.object(combat_spells, "evidence", return_value="x"), \
                self.assertRaisesRegex(ValueError, "not dismissible"):
            combat_spells.compile_dismissal(DISMISS, 3, rule="Summon Monster I")

    def test_start_refuses_a_dismissal_of_no_summoning_rule(self):
        report = evoker(rule="Magic Missile")
        with self.assertRaisesRegex(ValueError, "dismissal names no summoning rule"):
            r.start([report, characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])],
                    [dict(id="Evoker", team="a", position=[0, 0, 0]),
                     dict(id="Hob", team="b", position=[30, 0, 0])], 4, scoped=True)


class Live(unittest.TestCase):
    def test_dismissal_ends_the_creature(self):
        for seed in range(10):
            state = summoned(encounter(seed))
            state, _ = r.step(state, {})  # the rat
            state, _ = r.step(state, {})  # the hobgoblin
            self.assertEqual(state["summons"]["Rat"]["state"], "active")
            slots = state["units"][0]["left"]["slot1"]
            state, log = r.step(state, dict(main=DISMISS))
            self.assertEqual((log["id"], log["round"]), ("Evoker", 3))
            self.assertIn(dict(actor=0, dismissed="Rat"), log["events"])
            self.assertEqual(state["summons"]["Rat"],
                             {"by": "Evoker", "state": "dismissed", "rule": "Summon Monster I",
                              "from": 2, "duration": 3, "until": 3})
            # No cost and no refund.
            self.assertEqual(state["units"][0]["left"]["slot1"], slots)
            state, log = r.step(state, {})
            self.assertEqual((log["id"], log.get("absent")), ("Rat", True))

    def test_controller_never_dismisses_on_its_own(self):
        state = summoned(encounter())
        for _ in range(9):
            state, log = r.step(state, {})
            self.assertFalse(any("dismissed" in e for e in log["events"]))

    def test_rejections_leave_state_unchanged(self):
        cases = []
        # Round 1: the creature is only declared; nothing has been cast.
        cases.append((encounter(), "no active summons to dismiss"))
        far = summoned(encounter(rat_at=60, hob_at=70))
        far, _ = r.step(far, {})
        far, _ = r.step(far, {})
        cases.append((far, "dismissal out of range"))
        expired = summoned(encounter())
        for _ in range(8):  # to the evoker's round-5 turn; the rat left at 5
            expired, _ = r.step(expired, {})
        cases.append((expired, "no active summons to dismiss"))
        for state, reason in cases:
            frozen = copy.deepcopy(state)
            with self.subTest(reason), self.assertRaisesRegex(ValueError, reason):
                r.step(state, dict(main=DISMISS))
            self.assertEqual(state, frozen)

    def test_dismissal_does_not_provoke(self):
        reached = set()
        for seed in range(10):
            state = summoned(encounter(seed, rat_at=20, opportunity=True))
            state, _ = r.step(state, {})
            state, _ = r.step(state, {})
            # The hobgoblin now threatens the evoker's square.
            state["actors"][2]["position"] = [5, 0, 0]
            before = state["units"][0]["native"]["hp"]
            after, log = r.step(state, dict(main=DISMISS))
            self.assertIn(dict(actor=0, dismissed="Rat"), log["events"])
            self.assertFalse(any("opportunity_attack" in e for e in log["events"]))
            self.assertEqual(after["units"][0]["native"]["hp"], before)
            # The same square provokes on a casting.
            _, log = r.step(state, dict(main="Magic Missile"))
            reached.add(any(e.get("provoked_by") == "Evoker" for e in log["events"]))
        self.assertEqual(reached, {True})


try:
    import kernel_bridge as bridge
    from test_native_combat import NATIVE, kernel
except ImportError:  # pragma: no cover
    NATIVE = False


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Kernel(unittest.TestCase):
    """The kernel turn resolves the dismissal as the reference does: each
    Live scene, stepped by both on the same retained dice, is identical
    turn by turn, and each rejection carries the reference's reason."""

    def replay(self, start, plans):
        walk, dice = copy.deepcopy(start), []
        for plan in plans:
            walk, log = r.step(walk, plan)
            dice += log["dice"]
        taped = dict(copy.deepcopy(start), tape=[list(d) for d in dice], cursor=0)
        python, native = copy.deepcopy(taped), copy.deepcopy(taped)
        events = []
        with bridge.native(kernel(), "replay"):
            for plan in plans:
                python, a = r.step(python, plan)
                native, b = bridge.turn(native, plan)
                self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
                self.assertEqual(json.dumps(python, sort_keys=True), json.dumps(native, sort_keys=True))
                events += a["events"]
        return python, events

    def test_dismissal_replays(self):
        for seed in range(6):
            with self.subTest(seed=seed):
                plans = [dict(main="Summon Monster I")] + [{}] * 5 + [dict(main=DISMISS), {}, {}]
                state, events = self.replay(encounter(seed), plans)
                self.assertIn(dict(actor=0, dismissed="Rat"), events)
                self.assertEqual(state["summons"]["Rat"]["state"], "dismissed")

    def test_dismissal_without_provoking_replays(self):
        for seed in range(6):
            with self.subTest(seed=seed):
                state = summoned(encounter(seed, rat_at=20, opportunity=True))
                state, _ = r.step(state, {})
                state, _ = r.step(state, {})
                state["actors"][2]["position"] = [5, 0, 0]
                state, events = self.replay(state, [dict(main=DISMISS)])
                self.assertIn(dict(actor=0, dismissed="Rat"), events)
                self.assertFalse(any("opportunity_attack" in e for e in events))

    def test_rejections_match(self):
        far = summoned(encounter(rat_at=60, hob_at=70))
        far, _ = r.step(far, {})
        far, _ = r.step(far, {})
        expired = summoned(encounter())
        for _ in range(8):
            expired, _ = r.step(expired, {})
        with bridge.native(kernel(), "simulation"):
            for state, reason in ((encounter(), "no active summons to dismiss"),
                                  (far, "dismissal out of range"),
                                  (expired, "no active summons to dismiss")):
                frozen = copy.deepcopy(state)
                with self.subTest(reason), self.assertRaisesRegex(ValueError, reason):
                    bridge.turn(state, dict(main=DISMISS))
                self.assertEqual(state, frozen)


@unittest.skipUnless(summon_receipt.DEFAULT.exists(), "local PH extraction unavailable")
class Receipts(unittest.TestCase):
    def test_pinned_spans_match_the_local_extraction(self):
        self.assertEqual(summon_receipt.receipts(), summon_receipt.pins())


if __name__ == "__main__":
    unittest.main()
