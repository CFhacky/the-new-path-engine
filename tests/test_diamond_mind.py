import unittest

from test_characters import card
import roster
import transcribed


class DiamondMind(unittest.TestCase):
    def resolve(self, name, save, params, face, dc=20):
        source = card("Source", abilities={
            "Check": dict(time="main", effects=[
                dict(op="energy", target="other", kind="force", value=10, save=save, dc=dc)
            ])
        })
        target = card("Target", saves={"ref": 0, "will": 0, "fort": 0}, abilities={
            "Counter": dict(transcription=name, params=params),
            "Wait": dict(time="main", effects=[dict(op="heal", value=0)]),
        })
        self.assertTrue(target["ready"], target["errors"])
        self.assertTrue(target["transcriptions"][0]["ocr_sha256"])
        actors = [
            dict(id="Source", team="a", position=[0, 0, 0]),
            dict(id="Target", team="b", position=[5, 0, 0]),
        ]
        state = roster.start([source, target], actors, 33, scoped=True)
        state.update(order=[0, 1], tape=[[20, face]])
        return roster.step(state, dict(main="Check"))

    def test_save_substitutions_use_the_correct_window_and_keep_natural_one(self):
        for name, save in (("Action Before Thought", "ref"), ("Mind Over Body", "fort")):
            state, log = self.resolve(name, save, {"concentration": 20}, 1)
            self.assertEqual(state["units"][1]["native"]["hp"], 40)
            self.assertIn("Counter", state["units"][1]["spent"])
            self.assertEqual(state["cursor"], 1)
            self.assertTrue(any(e.get("substitute") == save for e in log["events"]))
            state, _ = self.resolve(name, "will", {"concentration": 20}, 1)
            self.assertEqual(state["units"][1]["native"]["hp"], 30)
            self.assertNotIn("Counter", state["units"][1]["spent"])

    def test_diamond_defense_adds_initiator_level_to_one_actual_save(self):
        with self.assertRaisesRegex(ValueError, "initiator level 15"):
            transcribed.maneuver("Diamond Defense", initiator_level=14)
        for save in ("fort", "ref", "will"):
            state, log = self.resolve("Diamond Defense", save, {"initiator_level": 16}, 4)
            self.assertEqual(state["units"][1]["native"]["hp"], 40)
            self.assertIn("Counter", state["units"][1]["spent"])
            self.assertEqual(next(e["bonus"] for e in log["events"] if e.get("save") == save), 16)
        state, _ = self.resolve("Diamond Defense", "will", {"initiator_level": 30}, 1)
        self.assertEqual(state["units"][1]["native"]["hp"], 30)
