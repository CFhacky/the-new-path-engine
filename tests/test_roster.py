import unittest, json
from test_characters import card
import roster as r


def setup():
    reports = [
        card(
            x,
            pools={"daily": {"max": 2}},
            abilities={
                "pulse": dict(
                    time="main",
                    cost={"daily": 1},
                    effects=[dict(op="energy", kind="light", value=7, target="other")],
                )
            },
        )
        for x in ("Primary", "Aspect", "Visitor")
    ]
    people = [
        dict(id="primary", team="pair", position=[0, 0, 0], speed=20),
        dict(
            id="aspect",
            team="pair",
            position=[0, 5, 0],
            shared_hp="primary",
            shared_pools={"daily": "primary"},
        ),
        dict(id="visitor", team="other", position=[0, 0, 5], fly=20, exit=[0, 0, 25]),
    ]
    x = r.start(reports, people, 4)
    x["order"] = [0, 1, 2]
    return x


class Roster(unittest.TestCase):
    def test_link(self):
        x = setup()
        x, _ = r.step(x)
        x, _ = r.step(x)
        self.assertEqual([u["left"]["daily"] for u in x["units"]], [0, 0, 2])
        x, log = r.step(x, {"target": "aspect"})
        self.assertEqual([u["native"]["hp"] for u in x["units"]], [33, 33, 26])
        self.assertEqual([u["turns"] for u in x["units"]], [1, 1, 1])

    def test_escape(self):
        x = setup()
        x["order"] = [2, 0, 1]
        with self.assertRaises(ValueError):
            r.step(x, {"exit": True})
        y, _ = r.step(x, {"move": [0, 0, 25], "exit": True})
        self.assertEqual(y["winner"], "pair")
        self.assertEqual(y["escaped"], ["visitor"])
        self.assertEqual(y["units"][2]["native"]["hp"], 40)

    def test_future(self):
        x = setup()
        x["actors"][2]["arrival"] = 7
        for _ in range(18):
            x, log = r.step(x)
        self.assertEqual(x["units"][2]["turns"], 0)
        self.assertIsNone(x["winner"])
        x, log = r.step(x)
        self.assertEqual(log["round"], 7)
        self.assertEqual(x["units"][2]["native"]["hp"], 33)

    def test_paid(self):
        x = setup()
        with self.assertRaises(ValueError):
            r.step(x, {"move": [21, 0, 0]})
        with self.assertRaises(ValueError):
            r.step(x, {"move": [0, 0, 5]})
        with self.assertRaises(ValueError):
            r.step(x, {"move": [10, 0, 0], "main": "pulse"})
        y, _ = r.step(x, {"move": [10, 0, 0]})
        self.assertEqual(y["units"][2]["native"]["hp"], 40)
        self.assertEqual(x["actors"][0]["position"], [0, 0, 0])

    def test_standard(self):
        x = setup()
        x["actors"][0]["standard"] = ["pulse"]
        y, _ = r.step(x, dict(move=[10, 0, 0], main="pulse"))
        self.assertEqual(y["units"][2]["native"]["hp"], 33)
        self.assertEqual(y["units"][0]["left"]["daily"], 1)

    def test_private(self):
        x = setup()
        x["actors"][0]["perceived"] = []
        self.assertEqual(r.observation(x, "primary"), {"primary": [0, 0, 0]})
        self.assertIn("visitor", r.observation(x, "aspect"))
        with self.assertRaises(ValueError):
            r.step(x, dict(target="visitor"))
        y, _ = r.step(x)
        self.assertEqual(y["units"][2]["native"]["hp"], 40)
        self.assertIsNone(y.get("winner"))

    def test_resume(self):
        x, _ = r.step(setup())
        self.assertEqual(r.step(x), r.step(json.loads(json.dumps(x))))

    def test_shared_defeat(self):
        x = setup()
        x["order"] = [2, 0, 1]
        for u in x["units"][:2]:
            u["native"]["hp"] = 5
        y, _ = r.step(x)
        self.assertEqual(y["winner"], "other")
        self.assertEqual([u["native"]["hp"] for u in y["units"][:2]], [-2, -2])

    def test_third_team(self):
        x = setup()
        x["actors"][2]["team"] = "third"
        x["actors"].append(dict(id="extra", team="fourth", position=[1, 0, 0]))
        from copy import deepcopy

        x["units"].append(deepcopy(x["units"][2]))
        x["units"][2]["native"]["hp"] = 3
        x["sheets"].append(x["sheets"][2])
        x["score"].append(0)
        x["order"].append(3)
        y, _ = r.step(x, {"target": "visitor"})
        self.assertIsNone(y["winner"])
        self.assertEqual(y["units"][3]["native"]["hp"], 40)


class Historical(unittest.TestCase):
    def test_retained(self):
        import sys
        from pathlib import Path

        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples/roster"))
        import replay

        self.assertEqual(replay.volley(step=r.step)["dice"], 56)
        self.assertEqual(replay.withdrawal(step=r.step)["escaped"], ["Arauthator"])

    def test_tape_error_is_transactional(self):
        x = setup()
        x["tape"] = [[1, 1]]
        with self.assertRaises(ValueError):
            t = r.Turn(x)
            t.die(20)
        self.assertNotIn("cursor", x)

    def test_block_absent_target(self):
        x = setup()
        x["actors"][2]["arrival"] = 2
        with self.assertRaises(ValueError):
            r.step(x, {"target": "visitor"})

    def test_no_shared_reaction_budget(self):
        x = setup()
        x["index"] = 1
        x["units"][0]["reactions"] = 0
        y, _ = r.step(x)
        self.assertEqual(y["units"][0]["reactions"], 0)
        self.assertEqual(y["units"][1]["reactions"], 1)

    def test_aspect_sees_condition_but_owns_no_dream(self):
        x = setup()
        x["units"][0]["dreams"] = {
            "visitor": dict(engaged=True, learned=True, used=3, precision=True)
        }
        t = r.Turn(x)
        self.assertTrue(t.learned_against(1, 2, {}))
        self.assertEqual(t.dream_rounds(1, 2), 3)
        self.assertNotIn("precision", t.u[1].get("dream", {}))
