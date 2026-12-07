import json, sys, unittest
from unittest.mock import patch
from test_characters import a, s, cli, EX

sys.path.insert(0, str(EX))
import surface


def state(mode):
    ar, ri = surface.build(
        *(json.loads((EX / (k + ".json")).read_text()) for k in ("arik", "rilvyr")), mode
    )
    native = json.loads((EX / "rilvyr-native.json").read_text())
    reports = [a.validate(s.compile_sheet(x)) for x in ([ar], [ri, native])]
    cli.check_pair(reports, True)
    x = a.start(reports, 36)
    x["order"] = [0, 1]
    return x


class Surface(unittest.TestCase):
    def test_scenarios(self):
        for mode in surface.MODES:
            t = a.Turn(state(mode))
            self.assertEqual(t.mod(0, "accuracy"), 0)
            self.assertEqual(t.mod(0, "extra"), 1)
            self.assertEqual(t.c[0]["bab"], 20)
            self.assertEqual(t.c[0]["dodge"], 11 if mode in ("carrier", "sovereignty") else 10)

    def test_loss_then_choice(self):
        t = a.Turn(state("reveal"))
        t.lost(0, "disarmed")
        # Native unarmed Parry: skill 26 / 2 + 3 (owner ruling, 7 December 2026).
        self.assertEqual(t.form(0)["defense"], 16)
        self.assertFalse(t.eligible(0, "narrow routine"))
        y, _ = a.step(t.s, {"main": "pass"})
        self.assertEqual(y["units"][0]["form"], "talons")

    def test_storm_form_persists_through_disarm(self):
        # Owner ruling, 7 December 2026: only Tempest drops; the body form stays.
        t = a.Turn(state("storm"))
        t.u[0]["form"] = "storm"
        t.lost(0, "disarmed")
        self.assertEqual(t.u[0]["form"], "storm talons")
        self.assertTrue(t.form(0)["critical_immune"])
        self.assertTrue(t.eligible(0, "storm talons routine"))
        self.assertFalse(t.eligible(0, "storm routine"))

    def test_illegal_change(self):
        x = state("control")
        with self.assertRaises(ValueError):
            a.step(x, {"form": "storm"})
        self.assertEqual(x["units"][0]["form"], "narrow")

    def test_threshold(self):
        x = state("pressure")
        x["units"][0]["native"]["hp"] = 116
        y, log = a.step(x)
        self.assertEqual(y["units"][0]["form"], "talons")
        self.assertFalse(any(e.get("time") == "main" for e in log["events"]))

    def test_guard(self):
        t = a.Turn(state("open"))
        t.window = {"ac": 35}
        t.fire(0, "before")
        self.assertEqual(t.window["ac"], 39)
        self.assertEqual(t.window["reply"]["accuracy"], 30)
        self.assertEqual(t.u[0]["reactions"], 3)

    def test_recovery_and_toggle(self):
        x = state("open")
        x["units"][0]["native"]["hp"] = 222
        y, _ = a.step(x, {"form": "tempest", "main": "pass", "swift": "pass"})
        self.assertEqual(y["units"][0]["native"]["hp"], 227)
        self.assertEqual(y["units"][0]["form"], "tempest")

    def test_divisible(self):
        t = a.Turn(state("monk"))
        t.d[0].hp -= 6
        t.effect(0, t.rules[0]["Wholeness"]["effects"][0])
        self.assertEqual(t.u[0]["left"]["healing"], 16)

    def test_slots(self):
        for mode, name, total in [
            ("control", "narrow routine", 5),
            ("open", "storm routine", 11),
            ("open", "storm Balor", 15),
        ]:
            t = a.Turn(state(mode))
            calls = []

            def resolve(*args):
                calls.append(1)
                return dict(damage_dealt=0, hit_chassis=True)

            with patch.object(a.f, "resolve_strike", side_effect=resolve):
                if name.endswith("Balor"):
                    t.swift = True
                    t.fire(0, "swift", "Dream Knowledge")
                t.fire(0, "main", name)
            self.assertEqual(len(calls), total)

    def test_immunity_and_expiry(self):
        t = a.Turn(state("sovereignty"))
        t.fire(0, "main")
        t.lost(0, "disarmed")
        for kind in ("fire", "negative", "force", "radiant", "divine"):
            t.effect(0, dict(op="energy", kind=kind, value=7))
        self.assertEqual(t.d[0].hp, 312 - 21)
        t.u[0]["turns"] = 100
        t.expire(0, "end")
        self.assertEqual(t.u[0]["fatigue"], 3)

    def test_adaptation(self):
        t = a.Turn(state("dream"))
        t.change(0, "storm", "test")
        with patch.object(t, "save", return_value=True):
            t.swift = True
            t.fire(0, "swift", "Dream Knowledge")
        t.swift = True
        self.assertFalse(t.eligible(0, "Dream Knowledge"))
        self.assertTrue(t.eligible(0, "storm Balor"))

    def test_manual(self):
        x = state("carrier")
        y, log = a.step(x, {"swift": "pass", "main": "Command (halt)"})
        self.assertEqual(y["units"][0]["left"]["pact"], 1)
        self.assertTrue(any(e.get("sr") == 31 for e in log["events"]))

    def test_replay(self):
        x = state("open")
        self.assertEqual(a.step(x), a.step(json.loads(json.dumps(x))))

    def test_two_hand(self):
        t = a.Turn(state("twohand"))
        self.assertEqual(t.form(0)["defense"], 14)
        self.assertEqual(t.rules[0]["narrow routine"]["effects"][0]["bonus"], 9)

    def test_declared_guard_reply(self):
        t = a.Turn(state("open"))
        t.window = {"ac": 33, "ranged": True}
        self.assertFalse(t.fire(0, "before"))

    def test_unbalanced_and_spare(self):
        for mode, expected in [("monk", 10), ("spare", 14), ("twohand", 14)]:
            t = a.Turn(state(mode))
            t.u[0]["committed"] = True
            ratings = []

            def resolve(*args):
                ratings.append(args[-1].rating())
                return dict(damage_dealt=0, hit_chassis=True)

            with patch.object(a.f, "resolve_strike", side_effect=resolve):
                t.profile(1, dict(accuracy=1, dice="1d6"))
            self.assertEqual(ratings, [expected])

    def test_fused_rider(self):
        f = a.f
        d = f.Defender("B", ac=12, hp=100, max_hp=100, dr=99)
        d.all_out = True
        h = f.StrikeHooks(natural_limits=True, fury=False, riders=lambda: [dict(applied=7)])
        with f.using_dice(lambda n: n):
            event = f.resolve_strike(
                f.Attacker("A"), d, f.Strike("B", -90), f.STANCES["Guarded"], h
            )
        self.assertEqual(event["damage_dealt"], 7)
        self.assertEqual(d.hp, 93)

    def test_natural_one(self):
        f = a.f
        with f.using_dice(lambda n: 1):
            event = f.resolve_strike(
                f.Attacker("A"),
                f.Defender("B"),
                f.Strike("B", 100),
                f.STANCES["Guarded"],
                f.StrikeHooks(natural_limits=True),
            )
        self.assertFalse(event["hit_chassis"])
