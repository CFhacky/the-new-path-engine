import json, sys, unittest
from unittest.mock import patch
from test_characters import a, s, cli, EX

sys.path.insert(0, str(EX))
from exhibition import configure


def fixture(mode="luck"):
    ar, ri = configure(
        *(json.loads((EX / (k + ".json")).read_text()) for k in ("arik", "rilvyr")), mode
    )
    native = json.loads((EX / "rilvyr-native.json").read_text())
    reports = [a.validate(s.compile_sheet(x)) for x in ([ar], [ri, native])]
    cli.check_pair(reports, True)
    state = a.start(reports, 7)
    state.update(index=2, order=[1, 0])
    return a.Turn(state)


class Opening(unittest.TestCase):
    def check_roll(self, dice, mode="luck"):
        t = fixture(mode)
        with patch.object(t, "die", side_effect=dice), patch.object(t, "profile") as routine:
            t.fire(1, "main")
        return t, routine

    def test_delay(self):
        t = fixture()
        t.s["index"] = 1
        self.assertFalse(t.eligible(1, "Combat Familiarity"))

    def test_unrecognized(self):
        t, r = self.check_roll([1])
        self.assertFalse(t.events[0]["slot_spent"])
        self.assertFalse(t.eligible(1, "Combat Familiarity"))
        self.assertFalse(r.call_args.args[1].get("_spent_slot"))

    def test_attention_tie(self):
        t, _ = self.check_roll([10, 10, 11])
        self.assertFalse(t.events[0]["slot_spent"])

    def test_contest_tie(self):
        t, r = self.check_roll([10, 20, 1, 10, 14])
        self.assertTrue(r.call_args.args[1]["_spent_slot"])
        self.assertFalse(t.events[0]["changed"])
        self.assertEqual(t.u[0]["left"]["luck"], 1)

    def test_replacement(self):
        t, _ = self.check_roll([10, 20, 1, 10, 1, 20])
        self.assertEqual(t.u[0]["left"]["luck"], 0)
        self.assertFalse(t.events[0]["changed"])

    def test_fallback_and_serialization(self):
        t, _ = self.check_roll([10, 20, 1, 20, 1, 1])
        t = a.Turn(json.loads(json.dumps(t.s)))
        for name in ("Ordinary", "Retaliate", "Sovereign slot"):
            self.assertFalse(t.eligible(0, name))
            self.assertTrue(t.eligible(0, "Monk " + name))
        self.assertFalse(t.done())

    def test_no_luck(self):
        t, _ = self.check_roll([10, 20, 1, 20, 1], "hold")
        self.assertTrue(t.events[0]["changed"])

    def test_paid(self):
        t = fixture()
        t.d[1].ac = 100
        t.d[1].hp = 999
        t.s["order"] = [0, 1]
        state, event = a.step(t.s, {"main": "Ordinary"})
        self.assertEqual(state["units"][0]["left"]["sovereign"], 3)
        self.assertEqual(sum("hit_chassis" in e for e in event["events"]), 6)

    def test_saves(self):
        t = fixture()
        with patch.object(a.f, "roll_d20", return_value=19):
            t.save(0, "will", 10, ["enchantment", "spell_or_sla", "enchantment"])
            t.save(0, "ref", 10, ["spell_or_effect"])
        self.assertEqual([e["bonus"] for e in t.events], [19, 25])

    def test_control(self):
        self.assertNotIn("Combat Familiarity", fixture("control").rules[1])

    def test_declaration_miss_costs_once(self):
        t = fixture("monk")
        with patch.object(
            a.f, "resolve_strike", return_value={"damage_dealt": 0, "hit_chassis": True}
        ):
            t.fire(0, "main", "Monk Ordinary")
        self.assertEqual(t.u[0]["left"]["stun_daily"], 12)
        self.assertEqual(t.u[0]["left"]["stun_round"], 0)
        self.assertFalse(t.disabled(1))

    def test_declaration_one_save_and_expiry(self):
        t = fixture("monk")
        t.i = 0
        before = t.mod(1, "ac")
        with patch.object(
            a.f, "resolve_strike", return_value={"damage_dealt": 1, "hit_chassis": True}
        ), patch.object(t, "save", return_value=False) as save:
            t.fire(0, "main", "Monk Ordinary")
        save.assert_called_once_with(1, "fort", 24)
        self.assertTrue(t.disabled(1))
        self.assertEqual(t.mod(1, "ac"), before - 2)
        _, event = a.step(t.s)
        self.assertTrue(event["skipped"])
        state, _ = a.step(t.s)
        self.assertFalse(a.Turn(state).disabled(1))

    def test_base_context_without_speed(self):
        t = fixture()
        t.u[0]["mods"] = []
        with patch.object(a.f, "roll_d20", return_value=19):
            t.save(0, "ref", 10, ["spell_or_effect"])
        self.assertEqual(t.events[0]["bonus"], 24)
