import unittest, json
from pathlib import Path
from test_roster import setup, r
from test_characters import card
from test_live_ready import fixture, hold
import characters as cli
import terrain


ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "characters"


def box(*tags):
    return dict(min=[2, -1, 0], max=[4, 1, 8], tags=list(tags))


class Scene(unittest.TestCase):
    def test_death_throes_uses_explicit_scene_save_dc_and_targets(self):
        attacker = card(
            "Lethal source",
            saves={"fort": 0, "ref": 0, "will": 0},
            abilities={
                "Lethal pulse": dict(
                    time="main",
                    effects=[dict(op="energy", target="other", kind="force", value=500)],
                )
            },
        )
        arik = cli.compile_files([EX / "arik.json"])
        witness = card("Witness", saves={"fort": 0, "ref": 0, "will": 0})
        actors = [
            dict(id="attacker", team="hostile", position=[5, 0, 0]),
            dict(
                id="arik",
                team="arik",
                position=[0, 0, 0],
                lethal_bindings={
                    "Death Throes": {
                        "save": "fort",
                        "dc": 100, "success": "half", "odd_to": "fire",
                        "targets": ["attacker", "nearby", "far"],
                    }
                },
            ),
            dict(id="nearby", team="hostile", position=[20, 0, 0]),
            dict(id="far", team="hostile", position=[40, 0, 0]),
        ]
        state = r.start([attacker, arik, witness, attacker], actors, 121, scoped=True)
        state["order"] = [0, 1, 2, 3]
        state, first = r.step(state, {"target": "arik", "main": "Lethal pulse"})
        self.assertEqual(state["units"][1]["native"]["hp"], 1)
        self.assertEqual(state["units"][1]["left"]["essence"], 0)
        self.assertFalse(any("lethal_trigger" in event for event in first["events"]))

        state["index"] = 0
        from copy import deepcopy

        for success in ("half", "negate"):
            trial = deepcopy(state)
            binding = trial["actors"][1]["lethal_bindings"]["Death Throes"]
            binding.update(dc=0, success=success, odd_to="negative")
            _, trace = r.step(trial, {"target": "arik", "main": "Lethal pulse"})
            total = next(e["burst"] for e in trace["events"] if e.get("lethal_trigger"))
            packets = [
                e["value"] for e in trace["events"]
                if e.get("effect") == "energy" and e.get("target") == 2
            ]
            half = total // 2
            self.assertEqual(packets, [] if success == "negate" else [half // 2, (half + 1) // 2])

        before = [state["units"][i]["native"]["hp"] for i in (0, 2, 3)]
        state, second = r.step(state, {"target": "arik", "main": "Lethal pulse"})
        self.assertEqual(state["units"][1]["native"]["hp"], 1)
        self.assertEqual(state["units"][1]["left"]["death_throes"], 0)
        self.assertLess(state["units"][0]["native"]["hp"], before[0])
        self.assertLess(state["units"][2]["native"]["hp"], before[1])
        self.assertEqual(state["units"][3]["native"]["hp"], before[2])
        trigger = next(event for event in second["events"] if event.get("lethal_trigger"))
        for target in (0, 2):
            packets = [e["value"] for e in second["events"] if e.get("effect") == "energy" and e.get("target") == target and e.get("actor") == 1]
            self.assertEqual(packets, [(trigger["burst"] + 1) // 2, trigger["burst"] // 2])
        self.assertEqual(trigger["affected"], ["attacker", "nearby"])
        self.assertEqual(trigger["excluded"], ["far"])
        self.assertEqual((trigger["save"], trigger["dc"], trigger["radius"]), ("fort", 100, 30))
        self.assertEqual(
            trigger["source"]["sha256"],
            "7cd23f60030830aea98aa7f72a3ad823f428a0d023ffe63bd4a72e740eb66699",
        )
        self.assertEqual(
            sum(event.get("save") == "fort" and "roll" in event for event in second["events"]),
            2,
        )

        state["order"] = [3, 1, 0, 2]
        state["index"] = 0
        state, third = r.step(state, {"target": "arik", "main": "Lethal pulse"})
        self.assertLessEqual(state["units"][1]["native"]["hp"], 0)
        self.assertFalse(any(event.get("lethal_trigger") for event in third["events"]))

    def test_death_throes_burst_takes_every_creature_but_the_source(self):
        """Owner ruling 2026-12-07: "burst" targets every creature in the
        radius, allies included, but not Arik himself."""
        attacker = card(
            "Lethal source",
            saves={"fort": 0, "ref": 0, "will": 0},
            abilities={
                "Lethal pulse": dict(
                    time="main",
                    effects=[dict(op="energy", target="other", kind="force", value=500)],
                )
            },
        )
        arik = cli.compile_files([EX / "arik.json"])
        ally = card("Ally", saves={"fort": 0, "ref": 0, "will": 0})
        binding = dict(save="fort", dc=100, targets="burst", success="half", odd_to="fire")
        actors = [
            dict(id="attacker", team="hostile", position=[5, 0, 0]),
            dict(id="arik", team="arik", position=[0, 0, 0], lethal_bindings={"Death Throes": binding}),
            dict(id="ally", team="arik", position=[10, 0, 0]),
            dict(id="far", team="hostile", position=[40, 0, 0]),
        ]
        state = r.start([attacker, arik, ally, attacker], actors, 121, scoped=True)
        state["order"] = [0, 1, 2, 3]
        state["units"][1]["left"]["essence"] = 0
        before = [state["units"][i]["native"]["hp"] for i in (0, 2, 3)]
        state, log = r.step(state, {"target": "arik", "main": "Lethal pulse"})
        trigger = next(e for e in log["events"] if e.get("lethal_trigger"))
        self.assertEqual(trigger["affected"], ["attacker", "ally"])
        self.assertEqual(trigger["excluded"], ["far"])
        self.assertEqual(state["units"][1]["native"]["hp"], 1)
        self.assertLess(state["units"][0]["native"]["hp"], before[0])
        self.assertLess(state["units"][2]["native"]["hp"], before[1])
        self.assertEqual(state["units"][3]["native"]["hp"], before[2])
        bad = [dict(x) for x in actors]
        bad[1]["lethal_bindings"] = {"Death Throes": dict(binding, targets="everyone")}
        with self.assertRaisesRegex(ValueError, "invalid lethal trigger targets"):
            r.start([attacker, arik, ally, attacker], bad, 1, scoped=True)

    def test_death_throes_rejects_missing_or_invented_scene_authority(self):
        arik = cli.compile_files([EX / "arik.json"])
        actors = [
            dict(id="arik", team="arik", position=[0, 0, 0]),
            dict(id="other", team="other", position=[5, 0, 0]),
        ]
        state = r.start([arik, card("Other")], actors, 1, scoped=True)
        state["units"][0]["left"]["essence"] = 0
        state["units"][0]["native"]["hp"] = 1
        state["order"] = [1, 0]
        hostile = card(
            "Other",
            abilities={
                "Lethal": dict(
                    time="main",
                    effects=[dict(op="energy", target="other", kind="force", value=2)],
                )
            },
        )
        state["sheets"][1] = hostile
        with self.assertRaisesRegex(ValueError, "requires scene binding"):
            r.step(state, {"target": "arik", "main": "Lethal"})
        invalid = list(actors)
        invalid[0] = dict(
            invalid[0],
            lethal_bindings={"Death Throes": {"dc": 24, "targets": ["other"]}},
        )
        with self.assertRaisesRegex(ValueError, "GM-supplied save"):
            r.start([arik, card("Other")], invalid, 1, scoped=True)

    def test_planar_displacement_protection_voluntary_transit_and_bypass(self):
        forced = dict(
            op="relocate",
            target="other",
            destination=[40, 0, 0],
            destination_plane="abyss",
            boundary="planar",
        )
        banisher = card(
            "Banisher",
            abilities={
                "Forced Planar Transit": dict(time="main", effects=[forced]),
                "Dark Prince Mass Teleport": dict(
                    time="main",
                    effects=[dict(forced, bypass_protection="dark_prince_mass_teleport")],
                ),
            },
        )
        arik = cli.compile_files([EX / "arik.json"])
        actors = [
            dict(id="banisher", team="hostile", position=[0, 0, 0]),
            dict(id="arik", team="arik", position=[5, 0, 0]),
        ]
        state = r.start([banisher, arik], actors, 19, scoped=True)
        state["order"] = [0, 1]

        blocked, log = r.step(
            state, dict(target="arik", main="Forced Planar Transit")
        )
        self.assertEqual(blocked["actors"][1]["position"], [5, 0, 0])
        self.assertNotIn("plane", blocked["actors"][1])
        ward = next(e for e in log["events"] if "protected_displacement" in e)
        self.assertEqual(ward["protected_displacement"], "Dimensional Anchor Pendant")
        self.assertEqual(
            ward["source"]["sha256"],
            "f03641120d769471de3f64ef417a15c4b709ca75415d75c77a465c0e7eef0b01",
        )

        bypassed, log = r.step(
            state, dict(target="arik", main="Dark Prince Mass Teleport")
        )
        self.assertEqual(
            (bypassed["actors"][1]["position"], bypassed["actors"][1]["plane"]),
            ([40, 0, 0], "abyss"),
        )
        self.assertNotIn("arik", r.observation(bypassed, "banisher"))
        relocation = next(e for e in log["events"] if e.get("relocated") == "arik")
        self.assertEqual(relocation["bypass_protection"], "dark_prince_mass_teleport")

        source = {
            "name": "Sourced planar ward",
            "url": "https://example.invalid/planar-ward",
            "sha256": "a" * 64,
        }
        traveler = card(
            "Traveler",
            inventory={
                "ward": {
                    "state": "worn",
                    "location": "throat",
                    "sources": [source],
                }
            },
            displacement_protections=[
                {
                    "item": "ward",
                    "boundary": "planar",
                    "bypass": [],
                    "source": source,
                }
            ],
            abilities={
                "Voluntary Transit": dict(
                    time="main",
                    effects=[
                        dict(
                            op="relocate",
                            destination=[9, 0, 0],
                            destination_plane="astral",
                            boundary="planar",
                            voluntary=True,
                        )
                    ],
                )
            },
        )
        voluntary = r.start(
            [traveler, card("Witness")],
            [
                dict(id="traveler", team="one", position=[0, 0, 0]),
                dict(id="witness", team="two", position=[5, 0, 0]),
            ],
            20,
        )
        voluntary["order"] = [0, 1]
        voluntary, _ = r.step(voluntary, dict(main="Voluntary Transit"))
        self.assertEqual(
            (voluntary["actors"][0]["position"], voluntary["actors"][0]["plane"]),
            ([9, 0, 0], "astral"),
        )
        self.assertNotIn("traveler", r.observation(voluntary, "witness"))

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
