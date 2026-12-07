import os
from pathlib import Path
import unittest

from scripts import characters, codex_bindings
from test_characters import card
import roster


class QuicksilverEquipment(unittest.TestCase):
    def test_retrieve_uses_extra_move_and_preserves_the_full_attack(self):
        bearer = card(
            "Bearer",
            ac=25,
            initial_form="empty",
            forms={"empty": {}, "sword": {}},
            abilities={
                "Quicksilver": dict(transcription="Quicksilver Motion"),
                "Full": dict(
                    time="main",
                    forms=["sword"],
                    effects=[dict(op="profile", accuracy=20, dice="1d6", offsets=[0, -5])],
                ),
            },
        )
        foe = card(
            "Foe",
            hp=100,
            ac=13,
            abilities={
                "Opportunity": dict(
                    time="main", effects=[dict(op="profile", accuracy=0, dice="1d6")]
                )
            },
        )
        actors = [
            dict(id="Bearer", team="a", position=[0, 0, 0]),
            dict(id="Foe", team="b", position=[5, 0, 0], opportunity="Opportunity"),
        ]
        state = roster.start([bearer, foe], actors, 12, scoped=True)
        state["order"] = [0, 1]
        state["dropped"] = {"Bearer": {"sword": [0, 0, 0]}}
        state["units"][1]["native"]["all_out"] = True
        state["tape"] = [[20, 10], [20, 10], [6, 3], [20, 10], [6, 4]]
        with self.assertRaisesRegex(ValueError, "retrieval spends move"):
            roster.step(state, dict(retrieve="sword", main="Full"))
        with self.assertRaisesRegex(ValueError, "extra move requires"):
            roster.step(state, dict(stride="Quicksilver", main="pass"))
        after, log = roster.step(state, dict(stride="Quicksilver", retrieve="sword", main="Full"))
        self.assertEqual(after["units"][0]["form"], "sword")
        self.assertIn("Quicksilver", after["units"][0]["spent"])
        self.assertNotIn("sword", after["dropped"]["Bearer"])
        events = log["events"]
        opportunity = next(i for i, e in enumerate(events) if "opportunity_attack" in e)
        payment = next(i for i, e in enumerate(events) if e.get("extra_move") == "retrieve")
        self.assertLess(opportunity, payment)
        self.assertEqual(sum(e.get("attacker") == "Bearer" for e in events), 2)

    @unittest.skipUnless(
        os.environ.get("NEW_PATH_CODEX_EXPORT"), "private Windows Codex unavailable"
    )
    def test_binds_quicksilver_from_original_codex(self):
        source = characters.open_references(Path(os.environ["NEW_PATH_CODEX_EXPORT"]))
        sheet = dict(system="35", features=["Quicksilver Motion"])
        patch, receipts = codex_bindings.bind(sheet, {}, source)
        self.assertEqual(receipts[0]["evidence"], "text match")
        self.assertEqual(
            patch["abilities"]["Quicksilver Motion"]["transcription"], "Quicksilver Motion"
        )
