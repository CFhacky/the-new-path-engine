"""GURPS resisted spells: the quick_contest effect on the reference turn and the kernel turn.

``{"op": "quick_contest", "target": "other", "skill": S, "resist": "ht",
"effects": [...]}`` is the Resisted Spells rule of GURPS Basic Set 3e (revised)
p. 150-151: the caster rolls 3d6 against the spell skill; a failure ends it and
a critical success works without resistance. Over 16, against a creature, the
caster rolls against 16 or the subject's resistance, whichever is higher.
Otherwise the subject rolls its resisting attribute (the card's
``native_attributes``; Will falls back to IQ as GCS derives it) and resists
when it makes the roll by at least the caster's margin, so ties go to the
subject (the Quick Contest of p. 87). A roll of 17 or 18 always fails (p. 45);
3 or 4 is always a critical success, 5 at 15+, 6 at 16+ (p. 86).

Every scene is stepped with ``roster.step`` and replayed on the kernel turn
with the reference's dice retained: logs and states must be identical. The
scripted scenes fix the contest's dice to reach each branch.
"""

import copy
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "examples" / "characters"),
                str(ROOT)]
import abilities as a, kernel_bridge as bridge, pit, roster as r  # noqa: E402
from importers import codex_gurps3e as g  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

SLOW = {"op": "mod", "target": "other", "stat": "accuracy", "value": -2, "until": "encounter",
        "group": "qc.test"}
PLAN = {"main": "QC", "swift": "pass"}


def contest(skill=12, resist="ht", **extra):
    return dict(op="quick_contest", target="other", skill=skill, resist=resist,
                effects=[copy.deepcopy(SLOW)], **extra)


def dumps(x):
    return json.dumps(x, sort_keys=True)


def scene(effect, attrs=None, seed=0):
    """Rilvyr casts the rule "QC" at Arik (dx 17, ht 13 unless ``attrs``)."""
    sheets = pit.prepare("measured", "default")
    state = r.start(sheets, pit.actors(sheets, 5, None, False), seed, True)
    state["order"] = [1, 0]
    state["sheets"][1]["rules"]["QC"] = {"time": "main", "effects": [copy.deepcopy(effect)]}
    state["sheets"][1]["card"]["policy"].append("QC")
    state["units"][0]["native"].update(hp=999, ac=1, defense_value=0)
    if attrs is not None:
        state["sheets"][0]["card"]["native_attributes"] = dict(attrs)
    return state


def scripted_dice(state, faces):
    """The dice of one reference step whose first d6 rolls are ``faces``."""
    queue = list(faces)
    plain = a.Turn.die

    def die(self, n):
        if queue and n == 6:
            x = queue.pop(0)
            self.dice.append([n, x])
            return x
        return plain(self, n)

    with mock.patch.object(a.Turn, "die", die):
        _, log = r.step(copy.deepcopy(state), PLAN)
    assert not queue, "scripted dice left over"
    return log["dice"]


def contests(log):
    return [e for e in log["events"] if "quick_contest" in e]


class Validation(unittest.TestCase):
    def test_shapes(self):
        a.validate_effect(contest(), {})
        a.validate_effect(contest(resist="will", modifier=-3, resist_modifier=-2), {})
        bad = [dict(contest(), target="self"),
               contest(resist="per"), dict(contest(), save="will", dc=10),
               contest(skill="12"), contest(resist_modifier=1.5),
               dict(contest(), effects=[{"op": "pass"}])]
        for effect in bad:
            with self.subTest(effect=effect), self.assertRaises((ValueError, KeyError)):
                a.validate_effect(effect, {})

    def test_success_roll(self):
        self.assertEqual(a.gurps_success(17, 18), (False, False))
        self.assertEqual(a.gurps_success(4, 3), (True, True))
        self.assertEqual(a.gurps_success(5, 15), (True, True))
        self.assertEqual(a.gurps_success(6, 15), (True, False))
        self.assertEqual(a.gurps_success(16, 16), (True, False))


@unittest.skipUnless(NATIVE, "Rust unavailable")
class QuickContest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def same(self, state, dice):
        """One step on both turns over the same retained dice."""
        taped = dict(copy.deepcopy(state), tape=[list(d) for d in dice], cursor=0)
        python, log = r.step(copy.deepcopy(taped), PLAN)
        with bridge.native(self.exe, "replay"):
            native, other = bridge.turn(copy.deepcopy(taped), PLAN)
        self.assertEqual(dumps(log), dumps(other))
        self.assertEqual(dumps(python), dumps(native))
        return log, python

    def scripted(self, effect, faces, attrs=None):
        state = scene(effect, attrs)
        log, after = self.same(state, scripted_dice(state, faces))
        (event,) = contests(log)
        slowed = any(m["group"] == "qc.test" for m in after["units"][0]["mods"])
        self.assertEqual(slowed, event["result"] in ("critical", "overcome"))
        return event

    def test_tie_goes_to_the_subject(self):
        # Skill 12 rolls 9 (margin 3); HT 13 rolls 10 (margin 3).
        e = self.scripted(contest(), [3, 3, 3, 3, 3, 4])
        self.assertEqual((e["margin"], e["resist_margin"], e["result"]), (3, 3, "resisted"))
        e = self.scripted(contest(), [3, 3, 3, 4, 4, 3])
        self.assertEqual((e["resist_margin"], e["result"]), (2, "overcome"))

    def test_failed_resistance_never_resists(self):
        e = self.scripted(contest(skill=11), [6, 2, 3, 6, 6, 5])
        self.assertEqual((e["margin"], e["resist_margin"], e["result"]), (0, -4, "overcome"))

    def test_caster_failure_and_critical(self):
        e = self.scripted(contest(), [6, 6, 1])
        self.assertEqual(e["result"], "failed")
        self.assertNotIn("resist_rolls", e)
        e = self.scripted(contest(), [1, 1, 2])
        self.assertEqual(e["result"], "critical")
        self.assertNotIn("resist_rolls", e)

    def test_rule_of_sixteen(self):
        # Skill 20 against HT 13 rolls against 16.
        e = self.scripted(contest(skill=20), [5, 5, 5, 4, 4, 4])
        self.assertEqual((e["skill"], e["capped_from"], e["margin"], e["result"]), (16, 20, 1, "resisted"))
        # Against a higher resistance the cap is the resistance; 17 always fails.
        e = self.scripted(contest(skill=20, resist_modifier=5), [6, 6, 5])
        self.assertEqual((e["skill"], e["capped_from"], e["result"]), (18, 20, "failed"))
        # A caster at 16 or less is never capped.
        e = self.scripted(contest(skill=16), [3, 3, 4, 6, 6, 6])
        self.assertNotIn("capped_from", e)

    def test_resisting_attributes(self):
        e = self.scripted(contest(resist="will"), [3, 3, 3, 6, 6, 6], attrs={"iq": 11})
        self.assertEqual(e["resistance"], 11)
        e = self.scripted(contest(resist="will"), [3, 3, 3, 6, 6, 6], attrs={"iq": 11, "will": 14})
        self.assertEqual(e["resistance"], 14)
        e = self.scripted(contest(resist="iq", resist_modifier=-2), [3, 3, 3, 6, 6, 6],
                          attrs={"iq": 11})
        self.assertEqual(e["resistance"], 9)

    def test_missing_attribute_refused_alike(self):
        state = dict(scene(contest(resist="iq")), tape=[], cursor=0)
        with bridge.native(self.exe):
            with self.assertRaises(ValueError) as python:
                r.step(copy.deepcopy(state), PLAN)
            with self.assertRaises(ValueError) as native:
                bridge.turn(copy.deepcopy(state), PLAN)
        self.assertEqual(str(python.exception), str(native.exception))
        self.assertEqual(str(native.exception), "quick contest needs the subject's IQ")

    def test_kernel_refuses_bad_shapes(self):
        for effect in (dict(contest(), target="self"), contest(resist="per"),
                       dict(contest(), save="will"), contest(skill="12"),
                       dict(contest(), effects={})):
            with self.subTest(effect=effect):
                state = dict(scene(effect), tape=[], cursor=0)
                with bridge.native(self.exe), self.assertRaises(bridge.Unsupported) as caught:
                    bridge.turn(state, PLAN)
                self.assertEqual(str(caught.exception), "quick_contest record on QC")

    def test_random_contests_match(self):
        seen = set()
        for skill in (10, 13, 19):
            for seed in range(12):
                with self.subTest(skill=skill, seed=seed):
                    state = scene(contest(skill=skill), seed=seed)
                    walk, log = r.step(copy.deepcopy(state), PLAN)
                    log, _ = self.same(state, log["dice"])
                    for e in contests(log):
                        seen.add(e["result"])
                        total = sum(e["rolls"])
                        self.assertEqual(e["margin"], e["skill"] - total)
                        if e["result"] in ("resisted", "overcome"):
                            made = a.gurps_success(sum(e["resist_rolls"]), e["resistance"])[0]
                            self.assertEqual(e["result"] == "resisted",
                                             made and e["resist_margin"] >= e["margin"])
        self.assertEqual(seen, {"failed", "resisted", "overcome", "critical"})

    def test_agonize_leaves_the_subject_helpless(self):
        """The converted GURPS Grimoire (3e) Agonize: overcome, the subject
        skips its turns for the encounter on both turns."""
        rules, receipt = g.compile_spell("Agonize", skill=14)
        rule = rules["Agonize"]
        self.assertEqual(rule["fatigue"], 8)
        (qc,) = rule["effects"]
        self.assertEqual((qc["op"], qc["resist"], qc["skill"]), ("quick_contest", "ht", 14))
        self.assertEqual(qc["effects"], [dict(op="mod", target="other", stat="skip", value=1,
                                              until="encounter", group="g3.agonize.skip")])
        self.assertIn("1 minute duration taken as the whole encounter", receipt["omitted"])
        state = scene(qc)
        log, after = self.same(state, scripted_dice(state, [3, 3, 3, 6, 6, 5]))
        self.assertEqual(contests(log)[0]["result"], "overcome")
        self.assertTrue(any(m["stat"] == "skip" for m in after["units"][0]["mods"]))
        # Arik's next turn is suppressed on both turns.
        dice = r.step(copy.deepcopy(after), {"main": "auto"})[1]["dice"]
        taped = dict(copy.deepcopy(after), tape=[list(d) for d in dice], cursor=0)
        python, plog = r.step(copy.deepcopy(taped), {"main": "auto"})
        with bridge.native(self.exe, "replay"):
            native, nlog = bridge.turn(copy.deepcopy(taped), {"main": "auto"})
        self.assertEqual(dumps(plog), dumps(nlog))
        self.assertEqual(dumps(python), dumps(native))
        self.assertFalse([e for e in plog["events"] if e.get("actor") == 0 and "ability" in e])


if __name__ == "__main__":
    unittest.main()
