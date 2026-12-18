"""Ability damage, drain and healing (abilities ABILITY_DAMAGE), on both engines.

``{op: "ability_damage", ability: <k>, value: N or dice}`` lowers one score
by that many points (``drain``: ability drain) for the encounter, capped at
the score left; the loss accumulates as one untyped modifier per score and
kind, and every derived value follows it. ``{op: "ability_heal"}`` heals it.
A score at 0 (ABILITY_ZERO): Constitution 0 kills, any other score at 0
leaves the creature helpless (D35E conditions "Ability Drained"). A target
that takes no loss (ABILITY_IMMUNE: a construct, an undead, a nonability, a
listed immunity) rolls nothing and logs why.

Each scene plays two D35E bestiary Owlbears through ``roster.step`` and the
kernel turn on one retained tape and compares logs and states.
"""

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "tests")]
import abilities as a, kernel_bridge as bridge, roster as r  # noqa: E402
from test_ability_scores import owlbear, rename, scene, taped  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import dumps  # noqa: E402

SEEDS = range(6)
SAP = {"time": "main", "effects": [
    {"op": "ability_damage", "ability": "str", "value": "2d6", "target": "other"}]}
WITHER = {"time": "main", "effects": [
    {"op": "ability_damage", "ability": "con", "value": "3d6", "target": "other",
     "save": "fort", "dc": 18, "half": True, "drain": True}]}
MEND = {"time": "main", "effects": [
    {"op": "ability_heal", "ability": "all", "drain": True}]}
# One rule, four losses: Strength damage, Wisdom damage, Wisdom drain and
# Constitution drain behind a save.
LEECH = {"time": "main", "effects": [
    {"op": "ability_damage", "ability": "str", "value": "1d4", "target": "other"},
    {"op": "ability_damage", "ability": "wis", "value": 1, "target": "other"},
    {"op": "ability_damage", "ability": "wis", "value": 1, "target": "other", "drain": True},
    {"op": "ability_damage", "ability": "con", "value": "1d4", "target": "other",
     "save": "fort", "dc": 30, "drain": True}]}


# A charged healing item as the item converter writes it: the fighter's own
# choice (adaptive use), never without ability damage to heal.
RESTORE = {"time": "main", "manual": True, "adaptive_use": True, "effects": [
    {"op": "ability_heal", "ability": "str", "value": 4}]}


def restoring(card):
    card["abilities"] = {"Restore": RESTORE, **card["abilities"]}


# Constitution damage against a creature with few hit points for its Hit Dice.
SICKEN = {"time": "main", "effects": [
    {"op": "ability_damage", "ability": "con", "value": 16, "target": "other"}]}
# Ability damage that does something else to one creature type: undead take
# no Strength damage, and the branch written for them still runs.
MOONLIGHT = {"time": "main", "effects": [
    {"op": "ability_damage", "ability": "str", "value": "2d4", "target": "other",
     "save": "fort", "dc": 15, "half": True,
     "by_type": [{"types": ["undead"], "effect": {
         "op": "mod", "stat": "skip", "value": 1, "turns": 2, "target": "other",
         "save": "will", "dc": 40, "group": "moonlight.helpless"}},
                 {"types": ["animal"], "effect": {
                     "op": "ability_damage", "ability": "wis", "value": 2, "target": "other"}}]}]}


def frail(card):
    """10 hit points on 5 Hit Dice."""
    rename(card)
    card["hp"] = 10


def typed(kind):
    def change(card):
        rename(card)
        card["type"] = {"type": kind, "subtypes": []}
    return change


def mindless(card):
    """No Constitution score, as the importers list a nonability."""
    rename(card)
    del card["attributes"]["con"]
    card["omitted"] = list(card.get("omitted", [])) + ["no Con score (nonability)"]


def warded(card):
    rename(card)
    card["effect_immunities"] = ["ability_drain"]


def touching(card):
    """The second Owlbear's natural attacks deal 1d4 Dexterity damage."""
    rename(card)
    for rule in card["abilities"].values():
        for e in rule["effects"]:
            if e.get("op") == "profile":
                e["on_hit"] = [{"op": "ability_damage", "ability": "dex", "value": "1d4",
                                "target": "other"}]


class Shape(unittest.TestCase):
    def test_validation(self):
        for e in (SAP, WITHER, MEND):
            a.validate_effect(e["effects"][0], {})
        a.validate_effect({"op": "ability_heal", "ability": "wis", "value": "1d4"}, {})
        with self.assertRaisesRegex(ValueError, "unknown ability"):
            a.validate_effect({"op": "ability_damage", "ability": "luck", "value": 2}, {})
        with self.assertRaisesRegex(ValueError, "every point"):
            a.validate_effect({"op": "ability_heal", "ability": "all", "value": 2}, {})
        with self.assertRaises(ValueError):
            a.validate_effect({"op": "ability_damage", "ability": "str", "value": -2}, {})

    def test_loss_accumulates_caps_and_heals(self):
        state = scene(0, owlbear(), owlbear(change=rename))
        turn = r.Turn(copy.deepcopy(state))
        base = turn.c[1]["attributes"]["str"]
        turn.ability_loss(0, 1, {"op": "ability_damage", "ability": "str"}, 3)
        turn.ability_loss(0, 1, {"op": "ability_damage", "ability": "str"}, 4)
        groups = [m for m in turn.u[1]["mods"] if m["group"] == "ability_damage.str"]
        self.assertEqual([m["value"] for m in groups], [-7])
        self.assertFalse(turn.helpless(1))
        turn.ability_loss(0, 1, {"op": "ability_damage", "ability": "str"}, 99)
        self.assertEqual(a.effective_score(turn.c[1], turn.u[1]["mods"], "str"), 0)
        self.assertEqual(turn.events[-2]["value"], base - 7)
        self.assertEqual(turn.events[-1], dict(actor=1, ability_zero="str", helpless=True))
        self.assertTrue(turn.helpless(1))
        turn.ability_loss(0, 1, {"op": "ability_heal", "ability": "str", "value": 5}, 5)
        self.assertEqual(a.effective_score(turn.c[1], turn.u[1]["mods"], "str"), 5)
        self.assertFalse(turn.helpless(1))
        turn.ability_loss(0, 1, {"op": "ability_heal", "ability": "all"}, 0)
        self.assertFalse([m for m in turn.u[1]["mods"] if m["group"].startswith("ability_")])

    def test_immunity(self):
        living = {"attributes": {}}
        self.assertIsNone(a.loss_immunity(living, "str", False))
        construct = {"type": {"type": "construct", "subtypes": []}}
        undead = {"type": {"type": "undead", "subtypes": []}}
        for k in a.ABILITIES:
            for drain in (False, True):
                self.assertEqual(a.loss_immunity(construct, k, drain), "construct")
            self.assertEqual(a.loss_immunity(undead, k, True), "undead")
            self.assertEqual(a.loss_immunity(undead, k, False),
                             "undead" if k in ("str", "dex", "con") else None)
        card = {"omitted": ["no Con score (nonability)"], "effect_immunities": ["ability_drain"]}
        self.assertEqual(a.loss_immunity(card, "con", False), "nonability")
        self.assertEqual(a.loss_immunity(card, "wis", True), "immune")
        self.assertIsNone(a.loss_immunity(card, "wis", False))

    def test_a_penalty_alone_never_leaves_a_score_at_zero(self):
        state = scene(0, owlbear(), owlbear(change=rename))
        turn = r.Turn(copy.deepcopy(state))
        turn.u[1]["mods"].append(dict(stat="str", value=-99, group="curse.str", until="encounter",
                                      expiry=0))
        self.assertEqual(a.zero_scores(turn.c[1], turn.u[1]["mods"]), [])
        self.assertFalse(turn.helpless(1))

    def test_constitution_zero_kills(self):
        state = scene(0, owlbear(), owlbear(change=rename))
        turn = r.Turn(copy.deepcopy(state))
        turn.ability_loss(0, 1, {"op": "ability_damage", "ability": "con", "drain": True}, 99)
        self.assertEqual(turn.d[1].hp, 0)
        self.assertIn(dict(actor=1, ability_zero="con", dead=True), turn.events)
        self.assertTrue(turn.done())

    def test_constitution_loss_leaves_one_hit_point_per_hit_die(self):
        # SRD Ability Score Loss: "A hit point score can't be reduced by
        # Constitution damage or drain to less than 1 hit point per Hit Die."
        state = scene(0, owlbear(), owlbear(change=frail))
        turn = r.Turn(copy.deepcopy(state))
        self.assertEqual((turn.d[1].hp, turn.d[1].max_hp, turn.c[1]["hd"]), (10, 10, 5))
        # Constitution 21 to 5 is +5 to -3: 40 hit points by the modifier.
        turn.ability_loss(0, 1, {"op": "ability_damage", "ability": "con"}, 16)
        self.assertEqual(turn.events[-1]["score"], 5)
        self.assertEqual(turn.events[-1]["hp"], 5)
        self.assertEqual((turn.d[1].hp, turn.d[1].max_hp), (5, 5))
        self.assertEqual(turn.u[1]["con_hp"], -5)
        self.assertFalse(turn.done())
        # More loss short of Constitution 0 takes no more hit points.
        turn.ability_loss(0, 1, {"op": "ability_damage", "ability": "con", "drain": True}, 4)
        self.assertEqual((turn.d[1].hp, turn.d[1].max_hp), (5, 5))
        self.assertNotIn("hp", turn.events[-1])
        # A wound still counts: the total stays at the floor, the wound below it.
        turn.d[1].hp = 2
        turn.ability_loss(0, 1, {"op": "ability_heal", "ability": "all", "drain": True}, 0)
        self.assertEqual((turn.d[1].hp, turn.d[1].max_hp), (7, 10))
        self.assertNotIn("con_hp", turn.u[1])
        # A sound owlbear (52 hit points) loses the full 40.
        turn = r.Turn(copy.deepcopy(scene(0, owlbear(), owlbear(change=rename))))
        turn.ability_loss(0, 1, {"op": "ability_damage", "ability": "con"}, 16)
        self.assertEqual((turn.d[1].hp, turn.d[1].max_hp), (12, 12))
        # Constitution 0 still kills.
        turn.ability_loss(0, 1, {"op": "ability_damage", "ability": "con"}, 5)
        self.assertEqual(turn.d[1].hp, 0)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelAbilityDamage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, plans):
        a_, b, out = copy.deepcopy(state), copy.deepcopy(state), []
        with bridge.native(self.exe, "replay"):
            for plan in plans:
                if a_["winner"] is not None:
                    break
                a_, la = r.step(a_, plan)
                b, lb = bridge.turn(b, plan)
                self.assertEqual(dumps(la), dumps(lb))
                self.assertEqual(dumps(a_), dumps(b))
                out.append((a_, la))
        self.assertEqual(b["cursor"], len(state["tape"]))
        return out

    def test_strength_damage_to_helpless(self):
        seen = []
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{"main": "Sap"}, {}] * 6 + [{}] * 10
                state = taped(scene(seed, owlbear({"Sap": SAP}), owlbear(change=rename)), plans)
                for _, log in self.parity(state, plans):
                    seen += [e for e in log["events"] if e.get("effect") == "ability_damage"]
        self.assertTrue(seen)
        self.assertTrue(any(e["score"] == 0 for e in seen), seen)

    def test_constitution_drain_with_half_save_and_heal(self):
        dead = healed = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{"main": "Wither"}, {"main": "Mend"}] * 5 + [{}] * 6
                first = owlbear({"Wither": WITHER})
                second = owlbear({"Mend": MEND}, change=rename)
                state = taped(scene(seed, first, second), plans)
                for _, log in self.parity(state, plans):
                    dead += sum(1 for e in log["events"] if e.get("ability_zero") == "con")
                    healed += sum(e["value"] for e in log["events"] if e.get("effect") == "ability_heal")
                plans = [{"main": "Wither"}, {}] * 6
                state = taped(scene(seed, first, owlbear(change=rename)), plans)
                for _, log in self.parity(state, plans):
                    dead += sum(1 for e in log["events"] if e.get("ability_zero") == "con")
        self.assertTrue(healed)
        self.assertTrue(dead)

    def test_immune_targets_roll_nothing(self):
        want = {
            "construct": [("str", "construct"), ("wis", "construct"), ("wis", "construct"),
                          ("con", "construct")],
            "undead": [("str", "undead"), ("wis", None), ("wis", "undead"), ("con", "undead")],
            "nonability": [("str", None), ("wis", None), ("wis", None), ("con", "nonability")],
            "warded": [("str", None), ("wis", None), ("wis", "immune"), ("con", "immune")],
            "animal": [("str", None), ("wis", None), ("wis", None), ("con", None)],
        }
        changes = {"construct": typed("construct"), "undead": typed("undead"),
                   "nonability": mindless, "warded": warded, "animal": typed("animal")}
        for name, change in changes.items():
            with self.subTest(target=name):
                plans = [{"main": "Leech"}, {}]
                state = taped(scene(1, owlbear({"Leech": LEECH}), owlbear(change=change)), plans)
                (_, log), _ = self.parity(state, plans)
                seen = [(e["stat"], e.get("immune")) for e in log["events"]
                        if e.get("effect") == "ability_damage"]
                self.assertEqual(seen, want[name])
                saves = [e for e in log["events"] if "save" in e]
                self.assertEqual(len(saves), 1 if want[name][-1][1] is None else 0, log["events"])

    def test_living_only_loss_spares_the_unliving(self):
        """"living": only a living target (SRD wraith, "Living creatures hit
        by a wraith's incorporeal touch ... Constitution drain"); an undead
        takes none, a card with no type is living. The score's own immunity
        is reported first, as for any loss."""
        touch = {"time": "main", "effects": [
            {"op": "ability_damage", "ability": "wis", "value": 1, "target": "other", "living": True}]}
        want = {"undead": "not living", "construct": "construct", "animal": None, "untyped": None}
        changes = {"undead": typed("undead"), "construct": typed("construct"),
                   "animal": typed("animal"), "untyped": rename}
        for name, change in changes.items():
            with self.subTest(target=name):
                plans = [{"main": "Touch"}, {}]
                state = taped(scene(1, owlbear({"Touch": touch}), owlbear(change=change)), plans)
                (_, log), _ = self.parity(state, plans)
                seen = [e.get("immune") for e in log["events"] if e.get("effect") == "ability_damage"]
                self.assertEqual(seen, [want[name]])

    def test_constitution_loss_leaves_one_hit_point_per_hit_die(self):
        plans = [{"main": "Sicken"}, {}, {"main": "Sicken"}, {}]
        state = taped(scene(2, owlbear({"Sicken": SICKEN}), owlbear(change=frail)), plans)
        runs = self.parity(state, plans)
        self.assertEqual(len(runs), 3)
        first = [e for e in runs[0][1]["events"] if e.get("effect") == "ability_damage"]
        self.assertEqual([(e["score"], e["hp"]) for e in first], [(5, 5)])
        native = runs[0][0]["units"][1]["native"]
        self.assertEqual((native["hp"], native["max_hp"]), (5, 5))
        self.assertIsNone(runs[0][0]["winner"])
        # The second dose reaches Constitution 0, which kills.
        self.assertIn(dict(actor=1, ability_zero="con", dead=True), runs[2][1]["events"])
        self.assertEqual(runs[2][0]["winner"], "a")

    def test_a_type_branch_runs_for_a_type_immune_to_the_loss(self):
        want = {"undead": ("by_type", 0), "animal": ("by_type", 1), "magical_beast": None}
        for kind, branch in want.items():
            with self.subTest(target=kind):
                plans = [{"main": "Moonlight"}, {}]
                state = taped(scene(3, owlbear({"Moonlight": MOONLIGHT}),
                                    owlbear(change=typed(kind))), plans)
                (after, log), _ = self.parity(state, plans)
                events = log["events"]
                marks = [e["by_type"] for e in events if "by_type" in e]
                losses = [(e["stat"], e.get("immune")) for e in events
                          if e.get("effect") == "ability_damage"]
                saves = [e["save"] for e in events if "save" in e]
                groups = [m["group"] for m in after["units"][1]["mods"]]
                if kind == "undead":
                    # No "immune" line: the Will save and the modifier instead.
                    self.assertEqual((marks, losses, saves), ([0], [], ["will"]))
                    self.assertIn("moonlight.helpless", groups)
                elif kind == "animal":
                    # The branch's own score is the one tested and damaged.
                    self.assertEqual((marks, losses, saves), ([1], [("wis", None)], []))
                    self.assertIn("ability_damage.wis", groups)
                else:
                    self.assertEqual((marks, losses, saves), ([], [("str", None)], ["fort"]))

    def test_a_fighter_heals_only_damage_it_has(self):
        plans = [{}, {"main": "Sap"}, {}, {}]
        state = scene(1, owlbear(change=restoring), owlbear({"Sap": SAP}, change=rename))
        state["adaptive"] = [0]
        logs = [log for _, log in self.parity(taped(state, plans), plans)]
        used = [[e["ability"] for e in log["events"] if "ability" in e] for log in logs]
        self.assertNotIn("Restore", used[0])
        self.assertEqual(used[2], ["Restore"])
        healed = [e["value"] for e in logs[2]["events"] if e.get("effect") == "ability_heal"]
        self.assertEqual(healed, [4])

    def test_on_hit_dexterity_damage(self):
        seen = []
        for seed in SEEDS:
            with self.subTest(seed=seed):
                plans = [{}] * 24
                state = taped(scene(seed, owlbear(), owlbear(change=touching)), plans)
                for _, log in self.parity(state, plans):
                    seen += [e for e in log["events"]
                             if e.get("effect") == "ability_damage" and e["stat"] == "dex"]
        self.assertTrue(seen)
        self.assertTrue(all(1 <= e["value"] <= 4 or e["score"] == 0 for e in seen), seen)


if __name__ == "__main__":
    unittest.main()
