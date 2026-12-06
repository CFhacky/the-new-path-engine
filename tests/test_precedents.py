"""Retained rehearsal and owner-ruling regressions; no campaign-state writes."""

import unittest
from unittest.mock import patch
from test_surface import state, a


class Precedents(unittest.TestCase):
    def test_retsu_retained_faces(self):
        t = a.Turn(state("open"))
        t.change(0, "tempest", "retained melee fixture")
        t.c[1]["saves"]["will"] = 24
        t.c[1]["dex_denial_loss"] = 8
        t.u[0]["mods"].append(
            dict(stat="sovereignty", value=1, group="sovereignty", until="encounter", expiry=0)
        )
        t.c[1]["ac"] = t.d[1].ac = 30
        t.u[1]["mods"] = []

        def resolved(actor, target, strike, stance, hooks):
            tmp = __import__("copy").copy(target)
            hooks.before(1, tmp)
            self.assertEqual(tmp.ac, 22)
            packets = hooks.riders() if hooks.riders else []
            seen.append([x for x in packets if x["kind"] == "precision"])
            return {"damage_dealt": 0, "hit_chassis": True}

        for turn, pair in [(5, (18, 9)), (8, (17, 13)), (9, (5, 4))]:
            t.events = []
            t.u[0]["turns"] = turn - 1
            t.s["index"] = 2 * (turn - 1)
            with patch.object(a.f, "resolve_strike", side_effect=resolved), patch.object(
                a.f, "roll_d20", side_effect=pair
            ):
                seen = []
                log = t.run({"main": "tempest routine", "swift": "Dream Knowledge"})
            row = next(e for e in log["events"] if e.get("save") == "will")
            self.assertEqual((row["roll"], row["bonus"]), (min(pair), 24))
            self.assertTrue(seen[0])
            self.assertFalse(any(seen[1:]))
        self.assertEqual(t.u[0]["dream"]["used"], 3)
        self.assertEqual(t.u[0]["left"]["souls"], 0)

    def test_failed_read_keeps_ac_and_no_precision(self):
        t = a.Turn(state("open"))
        with patch.object(t, "save", return_value=False), patch.object(
            a.f, "resolve_strike", return_value={"hit_chassis": True, "damage_dealt": 0}
        ):
            t.run({"main": "storm routine", "swift": "Dream Knowledge"})
            self.assertFalse(t.u[0]["dream"]["precision"])
            t.s["index"] = 2
            t.run({"main": "storm routine", "swift": "pass"})
            self.assertEqual(t.u[0]["dream"]["used"], 2)
            self.assertEqual(t.u[0]["left"]["souls"], 2)

    def test_uncanny_dodge(self):
        t = a.Turn(state("open"))
        with patch.object(t, "save", return_value=True), patch.object(
            a.f, "resolve_strike", return_value={"hit_chassis": True, "damage_dealt": 0}
        ):
            log = t.run({"main": "storm routine", "swift": "Dream Knowledge"})
        self.assertFalse(next(e for e in log["events"] if "dream_round" in e)["precision"])

    def test_halt(self):
        t = a.Turn(state("command"))
        t.change(0, "storm", "test")
        with patch.object(t, "save", return_value=False):
            t.fire(0, "opponent_end", "Cosmic Assertion")
        t.d[1].hp -= 10
        for n in range(1, 11):
            t.u[1]["turns"] = n
            self.assertTrue(t.disabled(1))
            t.expire(1, "end")
        self.assertFalse(t.disabled(1))
        self.assertFalse(t.done())

    def test_immunities(self):
        t = a.Turn(state("carrier"))
        for tag in ("magical_paralysis", "petrification"):
            t.effect(0, dict(op="mod", condition=tag, stat="skip", value=1))
            self.assertEqual(t.disabled(0), tag == "petrification")

    def test_arsenal(self):
        t = a.Turn(state("open"))
        t.u[0]["fatigue"] = 2
        values = []

        def attack(actor, target, strike, stance, hooks):
            values.append(strike.iterative_bonus)
            return dict(damage_dealt=0, hit_chassis=True)

        with patch.object(a.f, "resolve_strike", side_effect=attack):
            t.fire(0, "main", "Lightning Arsenal at 30 ft")
            t.profile(0, dict(op="profile", accuracy=31, dice="1d6"))
        self.assertEqual(values, [28, 28, 28, 28])
        t.s["distance_ft"] = 160
        with patch.object(a.f, "resolve_strike", side_effect=attack):
            t.fire(0, "main", "Lightning Arsenal at 30 ft")
        self.assertEqual(values[-3:], [27, 27, 27])
        t.s["distance_ft"] = 161
        self.assertFalse(t.eligible(0, "Lightning Arsenal at 30 ft"))

    def test_storm_critical(self):
        t = a.Turn(state("open"))
        with patch.object(
            a.f, "resolve_strike", return_value={"damage_dealt": 0, "hit_chassis": True}
        ) as resolve:
            resolve.side_effect = lambda _, target, *args: dict(
                damage_dealt=0, hit_chassis=True, immune=target.critical_immune
            )
            t.profile(1, dict(accuracy=31, dice="1d6"))
            self.assertTrue(t.events[-1]["immune"])
            self.assertFalse(t.d[0].critical_immune)
