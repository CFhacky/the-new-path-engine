import json, unittest
from test_roster import setup, r


def fixture():
    s = setup()
    s["order"] = [2, 1, 0]
    s["index"] = 17
    s["actors"][0]["standard"] = ["pulse"]
    return s


hold = dict(ready=dict(against="visitor", when="pulse", action="pulse", within=5))


class Live(unittest.TestCase):
    def test_interrupt_resume(self):
        s, _ = r.step(fixture(), hold)
        self.assertEqual(s["units"][0]["left"]["daily"], 2)
        s, log = r.step(json.loads(json.dumps(s)), dict(target="aspect", main="pulse"))
        self.assertEqual([e["actor"] for e in log["events"] if "ability" in e], [0, 2])
        self.assertEqual([u["native"]["hp"] for u in s["units"]], [33, 33, 33])
        self.assertEqual(s["units"][0]["left"]["daily"], 1)
        self.assertEqual(s["units"][0]["turns"], 1)
        self.assertEqual(s["timeline"]["pending"], ["aspect"])
        s, _ = r.step(s, dict(main="pass"))
        self.assertEqual(s["timeline"]["round"], 8)
        self.assertEqual(s["timeline"]["pending"], ["primary", "visitor", "aspect"])

    def test_cancel(self):
        s = fixture()
        s["units"][2]["native"]["hp"] = 5
        s, _ = r.step(s, hold)
        s, log = r.step(s, dict(main="pulse"))
        self.assertEqual(s["winner"], "pair")
        self.assertEqual(s["units"][2]["left"]["daily"], 2)
        self.assertTrue(any(e.get("cancelled") == "pulse" for e in log["events"]))

    def test_lost_contact_expires(self):
        s, _ = r.step(fixture(), hold)
        s["actors"][0]["perceived"] = []
        s, _ = r.step(s, dict(main="pulse"))
        s, _ = r.step(s, dict(main="pass"))
        s, log = r.step(s)
        self.assertIn(dict(expired="primary"), log["events"])
        self.assertEqual(s["units"][0]["left"]["daily"], 2)

    def test_no_double_spend(self):
        s = fixture()
        with self.assertRaises(ValueError):
            r.step(s, dict(hold, main="pulse"))
        self.assertNotIn("timeline", s)

    def test_out_of_range(self):
        s = fixture()
        s["actors"][2]["standard"] = ["pulse"]
        s, _ = r.step(s, hold)
        s, log = r.step(s, dict(move=[0, 0, 15], main="pulse"))
        self.assertIn("primary", s["held"])
        self.assertEqual(s["units"][0]["left"]["daily"], 2)

    def test_shared_pool_spent_before_trigger(self):
        s = fixture()
        s["order"] = [0, 1, 2]
        s["index"] = 0
        s["units"][0]["left"]["daily"] = 1
        s, _ = r.step(s, hold)
        s, _ = r.step(s, dict(main="pulse"))
        s, log = r.step(s, dict(main="pulse"))
        self.assertFalse(any("interrupt" in e for e in log["events"]))
        self.assertEqual(s["units"][0]["left"]["daily"], 0)

    def test_same_round_trigger(self):
        s = fixture()
        s.update(order=[0, 1, 2], index=0)
        s, _ = r.step(s, hold)
        s, _ = r.step(s, dict(main="pass"))
        s, _ = r.step(s, dict(main="pulse"))
        self.assertEqual(s["timeline"]["round"], 2)
        self.assertEqual(s["timeline"]["pending"], ["aspect", "primary", "visitor"])
