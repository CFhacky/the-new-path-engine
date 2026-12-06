import unittest, json
from test_roster import setup, r
from test_live_ready import fixture, hold
import terrain


def box(*tags):
    return dict(min=[2, -1, 0], max=[4, 1, 8], tags=list(tags))


class Scene(unittest.TestCase):
    def test_wall_and_route(self):
        s = setup()
        s["zones"] = [box("solid")]
        with self.assertRaises(ValueError):
            r.step(s, dict(move=[7, 0, 0]))
        new, _ = r.step(s, dict(path=[[1, 3, 0], [7, 3, 0], [7, 0, 0]]))
        self.assertEqual(new["actors"][0]["position"], [7, 0, 0])
        self.assertNotIn("visitor", r.observation(new, "primary"))

    def test_rough_overlap(self):
        self.assertEqual(terrain.cost([box("rough")] * 2, [0, 0, 0], [10, 0, 0]), 12)

    def test_darkness_and_ash(self):
        s = setup()
        s["actors"][2]["position"] = [6, 0, 0]
        s["zones"] = [box("dark")]
        self.assertNotIn("visitor", r.observation(s, "primary"))
        s["actors"][0]["darkvision"] = 120
        self.assertIn("visitor", r.observation(s, "primary"))
        s["zones"].append(dict(box("opaque"), end=1))
        self.assertNotIn("visitor", r.observation(s, "primary"))
        s["index"] = 3
        self.assertIn("visitor", r.observation(s, "primary"))

    def test_shadow(self):
        s = setup()
        s["actors"][0].update(shadow_step=90, darkvision=120)
        s["zones"] = [dict(min=[-1, -1, 0], max=[100, 1, 8], tags=["dark"])]
        with self.assertRaises(ValueError):
            r.step(s, dict(shadow=[91, 0, 0]))
        new, _ = r.step(s, dict(shadow=[80, 0, 0], main="pass"))
        self.assertEqual(new["actors"][0]["position"], [80, 0, 0])
        s["zones"].append(box("no_teleport"))
        with self.assertRaises(ValueError):
            r.step(s, dict(shadow=[80, 0, 0]))

    def test_cast_loss(self):
        s = fixture()
        s["actors"][2]["spells"] = {"pulse": dict(level=2, concentration=-30)}
        s, _ = r.step(s, hold)
        s, log = r.step(s, dict(main="pulse"))
        self.assertTrue(any(e.get("reason") == "concentration" for e in log["events"]))
        self.assertEqual(s["units"][0]["native"]["hp"], 40)
        self.assertEqual(s["units"][2]["left"]["daily"], 1)

    def test_waypoint(self):
        s = fixture()
        s, _ = r.step(s, dict(ready=dict(hold["ready"], when="@move", within=12)))
        s, log = r.step(s, dict(path=[[0, 0, 10], [0, 0, 20]]))
        self.assertEqual(sum("interrupt" in e for e in log["events"]), 1)
        self.assertEqual(s["units"][2]["native"]["hp"], 33)

    def test_ground_and_field(self):
        s = setup()
        s["actors"][0].update(
            requires_ground={"pulse": "conductive"},
            fields={"pulse": dict(half=[2, 2, 2], tags=["fog"], rounds=2)},
        )
        with self.assertRaises(ValueError):
            r.step(s, dict(main="pulse"))
        s["zones"] = [dict(min=[0, 0, 0], max=[1, 1, 0], tags=["conductive"])]
        s, _ = r.step(s, dict(main="pulse"))
        self.assertEqual(s["zones"][-1]["end"], 2)
        self.assertNotIn("visitor", r.observation(s, "primary"))

    def test_shared_automatic_survival(self):
        s = setup()
        s["sheets"][2]["card"]["survival_pool"] = "daily"
        s["units"][2]["native"]["hp"] = 4
        s, _ = r.step(s, dict(main="pulse"))
        self.assertEqual(s["units"][2]["native"]["hp"], 1)
        self.assertEqual(s["units"][2]["left"]["daily"], 1)

    def test_recovery_on_own_turn(self):
        s = setup()
        s["actors"][0]["regeneration"] = 20
        s["units"][0]["native"]["hp"] = 26
        s, _ = r.step(s)
        self.assertEqual(s["units"][0]["native"]["hp"], 40)

    def test_navigation(self):
        s = setup()
        s["zones"] = [box("solid")]
        out, _ = r.step(s, dict(toward=[10, 0, 0], main="pass"))
        self.assertEqual(out["actors"][0]["position"], [10, 0, 0])
        self.assertAlmostEqual(
            terrain.advance(
                [dict(min=[2, -50, 0], max=[4, 50, 1], tags=["rough"])], [0, 0, 0], [15, 0, 0], 10
            )[-1][0],
            8,
        )

    def test_sustained(self):
        s = setup()
        s["actors"][0]["sustain"] = {
            "pulse": dict(
                rounds=2,
                range=10,
                cl=20,
                effects=[dict(op="energy", target="other", kind="force", value=4)],
            )
        }
        s, log = r.step(s, dict(main="pulse"))
        self.assertEqual(len(log["dice"]), 1)
        for _ in range(3):
            s, log = r.step(json.loads(json.dumps(s)), dict(main="pass"))
        self.assertEqual(s["units"][2]["native"]["hp"], 29)
        self.assertEqual(s["units"][0]["left"]["daily"], 1)
        self.assertFalse(log["dice"])
        self.assertNotIn("ongoing", s["units"][0])

    def test_known_without_position(self):
        s = setup()
        s["actors"][0]["known"] = ["visitor"]
        s["actors"][2]["invisible"] = True
        info = r.awareness(s, "primary")
        self.assertEqual(info["unlocated"], ["visitor"])
        self.assertNotIn("visitor", info["located"])

    def test_area(self):
        s = setup()
        s["order"] = [2, 0, 1]
        s["sheets"][2]["rules"]["pulse"]["effects"][0].update(radius=10, secondary=3)
        s, _ = r.step(s, dict(target="primary", main="pulse"))
        self.assertEqual(s["units"][0]["native"]["hp"], 30)
        self.assertEqual(s["units"][1]["native"]["hp"], 30)
