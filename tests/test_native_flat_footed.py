"""Declared flat-footed defenders and the Lethal critical on the kernel.

Flat-footedness is a scenario declaration (CONTROL_FIXTURES.md): an actor
declared ``flat_footed`` keeps the flag until its own first turn begins. Each
scene runs ``roster.step`` and the kernel turn on the same retained dice and
compares logs and states. The scenes cover every effect of the flag: a
Zephyr Dance target loses the dodge-type AC, Battle Cunning applies against
a flat-footed target, Battle Clarity is lost while flat-footed, and a
flat-footed threatener makes an attack of opportunity only with a Combat
Reflexes source.

The Lethal critical (severity 7 or more) needs Strike to Injure, which only
the fused round carries; the roster turn's severity is one d6. Both are
pinned here: the fused round on a retained tape with the kernel's critical
table, and a d6 face of 7 refused alike by both turn resolvers.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "tests")]
import characters, fused_round as f, kernel_bridge as bridge, roster as r  # noqa: E402
from test_characters import card  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import dumps, refusal  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"


def taped(state, plans):
    """The state with the dice of its live reference turns as a retained tape."""
    sim, dice, plans = copy.deepcopy(state), [], list(plans)
    while sim["winner"] is None and plans:
        sim, log = r.step(sim, plans.pop(0))
        dice += log["dice"]
    out = copy.deepcopy(state)
    out["tape"], out["cursor"] = [list(x) for x in dice], 0
    return out


def hobgoblins(seed, flat_footed=True, change=None):
    """Two hobgoblin warriors 5 ft apart; H1 acts first and H2 is declared flat-footed."""
    hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
    second = dict(id="H2", team="b", position=[5, 0, 0])
    if flat_footed:
        second["flat_footed"] = True
    state = r.start([hob, copy.deepcopy(hob)], [dict(id="H1", team="a", position=[0, 0, 0]), second],
                    seed, scoped=True)
    state["order"] = [0, 1]
    if change:
        change(state)
    return state


def warblade(sheet, feature, level=None):
    sheet["card"].update(warblade_features=[feature], attributes={"int": 16})
    if level is not None:
        sheet["card"]["classes"] = {"warblade": level}


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelFlatFooted(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, plans):
        """Both resolvers turn by turn: the reference's (state, log) pairs."""
        a, b, out = copy.deepcopy(state), copy.deepcopy(state), []
        with bridge.native(self.exe, "replay"):
            for plan in plans:
                if a["winner"] is not None:
                    break
                a, la = r.step(a, plan)
                b, lb = bridge.turn(b, plan)
                self.assertEqual(dumps(la), dumps(lb))
                self.assertEqual(dumps(a), dumps(b))
                out.append((a, la))
        self.assertEqual(b["cursor"], len(state["tape"]))
        return out

    def test_zephyr_dance_target(self):
        """test_maneuver_damage_and_dodge's twin: flat-footed loses the dodge AC."""
        attacker = card("Blade", abilities={
            "Strike": dict(time="main", effects=[dict(op="profile", accuracy=10, dice="1d8")])})
        defender = card("Target", ac=20, abilities={
            "Zephyr Dance": dict(transcription="Zephyr Dance"),
            "Pass": dict(time="main", effects=[dict(op="heal", value=0)])})
        for flat_footed, ac in ((False, 24), (True, 20)):
            with self.subTest(flat_footed=flat_footed):
                target = dict(id="Target", team="b", position=[5, 0, 0])
                if flat_footed:
                    target["flat_footed"] = True
                actors = [dict(id="Blade", team="a", position=[0, 0, 0]), target]
                state = r.start([attacker, defender], actors, 2, scoped=True)
                state["order"] = [0, 1]
                state = taped(state, [dict(main="Strike")])
                (after, log), = self.parity(state, [dict(main="Strike")])
                event = next(e for e in log["events"] if e.get("attacker") == "Blade")
                self.assertEqual(event["target_ac"], ac)
                self.assertEqual("Zephyr Dance" in after["units"][1]["spent"], not flat_footed)
                self.assertEqual(after["units"][1].get("flat_footed"), True if flat_footed else None)

    def test_undeclared_flag_is_outside_the_kernel(self):
        """The reference takes ``flat_footed: false`` as no declaration; the
        kernel refuses any value but true (a recorded refusal, not a fallback)."""
        actors = [dict(id="H1", team="a", position=[0, 0, 0]),
                  dict(id="H2", team="b", position=[5, 0, 0], flat_footed=False)]
        hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
        state = r.start([hob, copy.deepcopy(hob)], actors, 0, scoped=True)
        self.assertNotIn("flat_footed", state["units"][1])
        state = taped(state, [{}])
        r.step(copy.deepcopy(state), {})
        with bridge.native(self.exe, "replay"), self.assertRaises(bridge.Unsupported) as caught:
            bridge.turn(copy.deepcopy(state), {})
        self.assertEqual(str(caught.exception), "flat-footed flag")

    def test_battle_cunning_against_a_flat_footed_target(self):
        def cunning(state):
            for sheet in state["sheets"]:
                warblade(sheet, "Battle Cunning")

        seen = 0
        for seed in range(8):
            for flat_footed in (True, False):
                with self.subTest(seed=seed, flat_footed=flat_footed):
                    state = taped(hobgoblins(seed, flat_footed, cunning), [{}] * 40)
                    played = self.parity(state, [{}] * 40)
                    first = [e for e in played[0][1]["events"] if "attacker" in e]
                    self.assertTrue(first)
                    # The opening swings meet a flat-footed target; none after it acts.
                    expected = 3 if flat_footed else 0
                    self.assertTrue(all(e.get("battle_cunning", 0) == expected for e in first))
                    later = [e for _, log in played[1:] for e in log["events"] if e.get("battle_cunning")]
                    self.assertEqual(later, [])
                    if len(played) > 1:
                        self.assertNotIn("flat_footed", played[1][0]["units"][1])
                    seen += flat_footed and any(e.get("hit_chassis") for e in first)
        self.assertGreater(seen, 0)

    def test_battle_clarity_while_flat_footed(self):
        """A Reflex save is made without Battle Clarity until the saver first acts."""
        flame = {"time": "main", "effects": [
            {"op": "energy", "kind": "fire", "target": "other", "value": "2d6",
             "save": "ref", "dc": 15, "half": True}]}

        def clarity(state):
            state["sheets"][0]["rules"]["Flame"] = copy.deepcopy(flame)
            state["sheets"][0]["card"]["policy"].append("Flame")
            warblade(state["sheets"][1], "Battle Clarity", level=2)
            for unit in state["units"]:
                unit["native"]["hp"] = 60

        plans = [dict(main="Flame"), dict(main="pass"), dict(main="Flame")]
        for seed in range(6):
            for flat_footed in (True, False):
                with self.subTest(seed=seed, flat_footed=flat_footed):
                    state = taped(hobgoblins(seed, flat_footed, clarity), plans)
                    played = self.parity(state, plans)
                    saves = [[e for e in log["events"] if e.get("save") == "ref"]
                             for _, log in (played[0], played[2])]
                    self.assertTrue(all(saves), saves)
                    # Reflex +1; Battle Clarity is min(Int 3, warblade 2) once H2 is not flat-footed.
                    self.assertEqual([s[0]["bonus"] for s in saves], [1 if flat_footed else 3, 3])

    def test_flat_footed_threatener_with_combat_reflexes(self):
        """test_qualification_tactics' twins: a flat-footed threatener strikes only with a source."""
        import pit

        reports = pit.prepare("measured", "default")
        no_reflexes = copy.deepcopy(reports)
        no_reflexes[0]["feat_checks"] = [x for x in no_reflexes[0]["feat_checks"]
                                         if x["name"] != "Combat Reflexes"]
        cases = [(reports, dict(path=[[10, 0, 0], [15, 0, 0]], main="pass", swift="pass"), 41, 1),
                 (no_reflexes, dict(move=[15, 0, 0], main="pass", swift="pass"), 43, 0)]
        for sheets, plan, seed, attacks in cases:
            with self.subTest(seed=seed):
                actors = pit.actors(sheets, 5)
                actors[0]["flat_footed"] = True
                actors[1]["position"] = [5, 0, 0]
                state = r.start(sheets, actors, seed, True)
                state["order"] = [1, 0]
                state = taped(state, [plan])
                (after, log), = self.parity(state, [plan])
                events = [e for e in log["events"] if "opportunity_attack" in e]
                self.assertEqual(len(events), attacks)
                if attacks:
                    self.assertEqual(events[0]["opportunity_attack"], "narrow single")
                    self.assertEqual(events[0]["remaining"], 7)
                    self.assertTrue(events[0]["source"])
                self.assertTrue(after["units"][0]["flat_footed"])


def lethal_round():
    """A Strike to Injure swing that drops the target onto the critical table."""
    return {"round_number": 1, "attacker": {
        "name": "A", "bab": 10, "attack_bonus": 5, "talents": ["Strike to Injure"],
        "weapon": {"name": "Sword", "dice": "1d8", "bonus": 4, "threat_range": 19, "crit_mult": 2,
                   "dmg_type": "slashing"},
        "strikes": [{"target": "D", "iterative_bonus": 10, "label": "swing"}]},
        "targets": [{"name": "D", "ac": 12, "dr": 0, "defense_skill": "Parry", "defense_value": 3,
                     "hp": 5}]}


# Seed 9 of random.Random: the swing hits, the target drops to -2 and the
# severity d6 shows 6, +1 for Strike to Injure.
LETHAL_TAPE = [[20, 15], [6, 5], [6, 3], [6, 3], [8, 3], [10, 3], [6, 6]]


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelLethal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def replay(self):
        tape = [list(x) for x in LETHAL_TAPE]

        def die(n):
            sides, face = tape.pop(0)
            self.assertEqual(sides, n)
            return face

        with f.using_dice(die):
            out = f.resolve_round(lethal_round())
        self.assertEqual(tape, [])
        return out

    def test_lethal_critical_on_a_retained_tape(self):
        reference = self.replay()
        with bridge.native(self.exe, "replay"):
            # The kernel's critical table (critical.rs) answers for the reference.
            self.assertIs(f._critical_backend.get(), bridge._critical)
            native = self.replay()
        self.assertEqual(json.dumps(reference, sort_keys=True), json.dumps(native, sort_keys=True))
        table = native["strike_log"][0]["crit_table"]
        self.assertEqual((table["severity_d6"], table["strike_to_injure_bonus"], table["severity_total"]),
                         (6, 1, 7))
        self.assertEqual(table["consequence"]["effect"], "lethal")
        self.assertTrue(table["severity"].startswith("Lethal"))
        # Recorded only (open owner question): Lethal neither ends nor disables.
        defender = native["defenders"]["D"]
        self.assertLessEqual(defender["hp"], 0)
        self.assertEqual((defender["incapacitated"], defender["crippled"]), (False, []))

    def test_turn_severity_is_one_d6(self):
        """The roster turn has no Strike to Injure: a d6 face of 7 is refused alike."""
        state = hobgoblins(0, flat_footed=False)
        sim, dice = copy.deepcopy(state), []
        while sim["winner"] is None:
            sim, log = r.step(sim, {})
            dice += log["dice"]
            if any("crit_table" in e for e in log["events"]):
                break
        else:
            self.fail("no critical table")
        # The severity die is the last d6 of the turn that drew the table.
        k = max(n for n, x in enumerate(dice) if x[0] == 6)
        start = copy.deepcopy(state)
        start["tape"], start["cursor"] = [list(x) for x in dice], 0
        start["tape"][k] = [6, 7]
        # The turns before the one that draws the severity die.
        prior = start
        while True:
            try:
                prior = r.step(copy.deepcopy(prior), {})[0]
            except ValueError:
                break
        expected = refusal(r.step, prior, {})
        with bridge.native(self.exe, "replay"):
            actual = refusal(bridge.turn, prior, {})
        self.assertEqual(expected, actual)
        self.assertIn("found [6, 7]", expected[0])
