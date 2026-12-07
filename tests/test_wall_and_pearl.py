import os
from pathlib import Path
import unittest

from scripts import characters, codex_bindings
from test_characters import card
import roster


def make(ability, params, *, gap=5, ranged=False, denied=False):
    attacker = card(
        "Blade",
        abilities={
            "Attack": dict(
                time="main",
                effects=[dict(op="profile", accuracy=10, dice="1d8", max_range=15, ranged=ranged)],
            )
        },
    )
    defender = card(
        "Target",
        ac=20,
        abilities={
            "Defense": dict(transcription=ability, params=params),
            "Pass": dict(time="main", effects=[dict(op="heal", value=0)]),
        },
    )
    actors = [
        dict(id="Blade", team="a", position=[0, 0, 0]),
        dict(id="Target", team="b", position=[gap, 0, 0], flat_footed=denied),
    ]
    state = roster.start([attacker, defender], actors, 22, scoped=True)
    state["units"][1]["native"]["all_out"] = True
    state["order"] = [0, 1]
    return state


class WallAndPearl(unittest.TestCase):
    def test_wall_of_blades_uses_current_ac_unless_the_counter_is_legal(self):
        state = make("Wall of Blades", {"attack": 13})
        state["tape"] = [[20, 12], [20, 15]]
        after, log = roster.step(state, dict(main="Attack"))
        counter = next(e for e in log["events"] if e.get("attacker") == "Blade")
        self.assertEqual((counter["target_ac"], counter["hit_chassis"]), (28, False))
        self.assertIn("Defense", after["units"][1]["spent"])
        for denied, disarmed in ((True, False), (False, True)):
            state = make("Wall of Blades", {"attack": 13}, denied=denied)
            if disarmed:
                state["units"][1].setdefault("statuses", []).append("disarmed")
            state["tape"] = [[20, 12], [8, 4]]
            after, log = roster.step(state, dict(main="Attack"))
            counter = next(e for e in log["events"] if e.get("attacker") == "Blade")
            self.assertEqual((counter["target_ac"], counter["hit_chassis"]), (20, True))
            self.assertNotIn("Defense", after["units"][1]["spent"])

    def test_pearl_applies_to_a_reach_miss_and_expires_at_next_own_turn(self):
        for ranged in (False, True):
            state = make("Pearl of Black Doubt", {}, gap=10, ranged=ranged)
            state["tape"] = [[20, 2]]
            after, _ = roster.step(state, dict(main="Attack"))
            self.assertEqual(roster.Turn(after).mod(1, "ac"), 0 if ranged else 2)
            ended, _ = roster.step(after, dict(main="pass"))
            self.assertEqual(roster.Turn(ended).mod(1, "ac"), 0)

    @unittest.skipUnless(
        os.environ.get("NEW_PATH_CODEX_EXPORT"), "private Windows Codex unavailable"
    )
    def test_binds_both_from_original_codex(self):
        source = characters.open_references(Path(os.environ["NEW_PATH_CODEX_EXPORT"]))
        sheet = dict(
            system="35",
            features=["Wall of Blades", "Pearl of Black Doubt"],
            parameters={"Wall of Blades": {"attack": 13}},
        )
        patch, receipts = codex_bindings.bind(sheet, {}, source)
        self.assertEqual(len(patch["abilities"]), 2)
        self.assertEqual([row["evidence"] for row in receipts], ["text match", "text match"])
