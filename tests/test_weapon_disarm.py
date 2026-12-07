import unittest

from test_characters import card
import roster


class WeaponDisarm(unittest.TestCase):
    def state(self, *, improved=False, counter=True, opportunity=False):
        forms = {
            "sword": {"item": "Test sword", "lost": {"disarmed": "empty"}},
            "empty": {},
        }
        feats = ["Combat Expertise", "Improved Disarm"] if improved else []
        attacker = card(
            "Rilvyr",
            hp=100,
            attributes={"int": 16},
            audit_feats=feats,
            initial_form="sword",
            forms=forms,
            abilities={
                "Weapon Disarm": dict(time="main", effects=[dict(op="disarm", target="other")])
            },
        )
        defender = card(
            "Opponent",
            hp=100,
            initial_form="sword",
            forms=forms,
            abilities={
                "Threat": dict(time="main", effects=[dict(op="profile", accuracy=30, dice="1d6")])
            },
        )
        self.assertTrue(attacker["ready"], attacker["errors"])
        actors = [
            dict(
                id="Rilvyr",
                team="a",
                position=[0, 0, 0],
                disarm_size=0,
                disarm_profiles={"sword": {"attack": 12, "grip": "two_hand"}},
            ),
            dict(
                id="Opponent",
                team="b",
                position=[5, 0, 0],
                disarm_size=1,
                disarm_profiles={"sword": {"attack": 12, "grip": "light", "locked": True}},
                counter_disarm=counter,
                **({"opportunity": "Threat"} if opportunity else {})
            ),
        ]
        state = roster.start([attacker, defender], actors, 23, scoped=True)
        state["order"] = [0, 1]
        return state

    def test_qualified_feat_adds_four_and_prevents_both_responses(self):
        state = self.state(improved=True, opportunity=True)
        state["tape"] = [[20, 13], [20, 10]]
        after, log = roster.step(state, dict(main="Weapon Disarm"))
        contest = next(e for e in log["events"] if e.get("disarm") == "attempt")
        self.assertEqual(contest["bonuses"], [20, 22])
        self.assertTrue(contest["improved_disarm"])
        self.assertTrue(contest["success"])
        self.assertEqual(after["units"][1]["form"], "empty")
        self.assertEqual(after["dropped"]["Opponent"]["sword"], [5, 0, 0])
        self.assertFalse(any("opportunity_attack" in e for e in log["events"]))

        state["tape"] = [[20, 1], [20, 20]]
        after, log = roster.step(state, dict(main="Weapon Disarm"))
        self.assertEqual(after["units"][0]["form"], "sword")
        self.assertEqual([e["disarm"] for e in log["events"] if "disarm" in e], ["attempt"])

    def test_ordinary_failure_allows_one_counter_without_another_opportunity(self):
        state = self.state()
        state["tape"] = [[20, 1], [20, 20], [20, 20], [20, 1]]
        after, log = roster.step(state, dict(main="Weapon Disarm"))
        contests = [e for e in log["events"] if "disarm" in e]
        self.assertEqual([e["disarm"] for e in contests], ["attempt", "counter"])
        self.assertEqual([e["success"] for e in contests], [False, True])
        self.assertEqual(after["units"][0]["form"], "empty")
        self.assertEqual(after["dropped"]["Rilvyr"]["sword"], [0, 0, 0])

    def test_damaging_opportunity_interrupts_before_the_contest(self):
        state = self.state(opportunity=True)
        state["units"][0]["native"]["all_out"] = True
        state["tape"] = [[20, 10], [6, 6], [6, 6], [6, 6], [6, 4]]
        after, log = roster.step(state, dict(main="Weapon Disarm"))
        self.assertLess(after["units"][0]["native"]["hp"], 100)
        self.assertTrue(any(e.get("disarm") == "interrupted" for e in log["events"]))
        self.assertFalse(any(e.get("disarm") == "attempt" for e in log["events"]))
        self.assertEqual(after["units"][1]["form"], "sword")
