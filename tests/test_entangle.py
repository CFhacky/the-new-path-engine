"""The entangled condition and grapples by effects on the reference turn and
the kernel turn.

An ``entangle`` effect (abilities.validate_entangle) leaves one record on its
target. Entangled: -2 on attack rolls and -4 Dexterity as modifiers of the
record's group (OpenTemple sp-Entangle On / sp-Web On), half speed, or no
movement when anchored; a release rule rolls the best listed escape check
against its DC (Strength: OpenTemple EntangleBreakFree; Escape Artist; a
grapple check). A creature whose sheet has no release rule gets Break Free
(OpenTemple's standard action for every creature that can break free) on
its turns while so entangled. A card without a Dexterity score takes the -4
on the Dexterity modifier its initiative carries; with neither, the
Dexterity part is recorded as not applied. Grappled by an effect: an opposed grapple check on
application, no movement, a grapple check at each of the source's turn starts
that applies the pulse when it succeeds (PRC8 nw_s0_evardsc.nss), and an
opposed grapple check to escape. A record counts down at its source's turn
starts, or ends with the persistent area that laid it.

Each scene runs on ``roster.step`` and on the kernel turn with the
reference's dice retained; logs and states must be identical, key order
included.
"""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples" / "characters"), str(ROOT / "tests")]
import abilities as a, characters, kernel_bridge as bridge, roster as r, terrain  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402
from test_native_turn import dumps, refusal, turns, with_tape  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
SEEDS = range(10)

BIND = dict(op="entangle", target="other", save="will", dc=14, anchored=True, rounds=3,
            escape={"str": 15, "escape_artist": 15}, group="bind")
LOOSE = dict(op="entangle", target="other", rounds=3, group="goo")
GRASP = dict(op="entangle", target="other", grapple=12, rounds=4, group="grasp",
             pulse=dict(op="energy", target="other", kind="force", value="1d6+4"))
PLANTS = dict(op="entangle", target="other", save="ref", dc=13, anchored=True,
              escape={"str": 20, "escape_artist": 20}, group="plants")
WEB = dict(op="entangle", target="other", save="ref", dc=14, anchored=True,
           escape={"str": 20, "escape_artist": 25}, partial={"anchored": False}, group="web")
ESCAPE = dict(time="main", held=True, cost={}, effects=[dict(op="release")])


def scene(seed, rule, hobs=([5, 0, 0], [15, 0, 0]), escape=True, ally=False, scores=True):
    """The evoker against hobgoblins, with ``rule`` as its "Snare" ability;
    each hobgoblin has Strength 13, Dexterity 11 and a release rule. With
    ``ally`` a second evoker stands with the first, acting after it.
    ``scores=False`` keeps the control card as written: no ability scores,
    initiative +1."""
    sheets = [characters.compile_files([CONTROLS / "evoker.json"])]
    sheets[0]["rules"]["Snare"] = dict(time="main", manual=True, cost={}, effects=[rule])
    sheets[0]["card"]["policy"].append("Snare")
    people = [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30)]
    if ally:
        sheets.append(characters.compile_files([CONTROLS / "evoker.json"]))
        people.append(dict(id="Ally", team="a", position=[0, 10, 0], speed=30))
    for n, at in enumerate(hobs):
        sheet = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
        if scores:
            sheet["card"]["attributes"] = dict(str=13, dex=11, con=12, int=10, wis=9, cha=8)
        if escape:
            sheet["rules"]["Break Free"] = copy.deepcopy(ESCAPE)
            sheet["card"]["policy"] = ["Break Free", *sheet["card"].get("policy", sheet["rules"])]
        sheets.append(sheet)
        people.append(dict(id=f"Hob{n}", team="b", position=list(at), speed=30,
                           standard=["Longsword"], opportunity="auto"))
    state = r.start(sheets, people, seed, scoped=True)
    state["order"] = list(range(len(people)))
    for u in state["units"]:
        u["native"]["hp"] = 80
    return state


def area(rounds=3, radius=20, effects=(PLANTS,), **extra):
    return dict(op="area", target="other", radius=radius, rounds=rounds, center="other",
                effects=[dict(e) for e in effects], **extra)


def events(logs):
    return [e for _, log in logs for e in log["events"]]


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Entangle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def parity(self, state, plans):
        state = with_tape(state, plans)
        reference = turns(r.step, copy.deepcopy(state), plans)
        with bridge.native(self.exe, "replay"):
            native = turns(bridge.turn, copy.deepcopy(state), plans)
        self.assertEqual(len(reference), len(native))
        for (a_, la), (b, lb) in zip(reference, native):
            self.assertEqual(dumps(la), dumps(lb))
            self.assertEqual(dumps(a_), dumps(b))
            self.assertEqual(json.dumps(a_), json.dumps(b))
        self.assertEqual(native[-1][0]["cursor"], len(state["tape"]))
        return reference

    def test_anchored_entanglement_and_escape(self):
        """A failed Will save entangles and anchors Hob0: the attack and
        Dexterity modifiers land, it breaks free with its release rule (the
        better of Strength and Escape Artist), and the record otherwise runs
        out at the evoker's third turn start."""
        plans = [{"main": "Snare"}, {}] + [{"main": "pass"}, {}] * 4
        landed = escaped = expired = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, BIND, hobs=([5, 0, 0],)), plans)
                for state, log in logs:
                    for e in log["events"]:
                        if e.get("effect") == "entangle":
                            landed += 1
                            record = state["units"][1].get("entangled")
                            self.assertTrue(record is None or record["group"] == "bind")
                        if "escape" in e:
                            self.assertIn(e["check"], ("str", "escape_artist"))
                            self.assertEqual(e["dc"], 15)
                            escaped += e["escape"] >= 15
                        if "entangle_ended" in e and log["actor"] == 0:
                            expired += 1
                for state, _ in logs:
                    u = state["units"][1]
                    groups = sorted(m["stat"] for m in u["mods"] if m["group"] == "bind")
                    self.assertEqual(groups, ["accuracy", "dex"] if "entangled" in u else [])
        self.assertGreater(landed, 0)
        self.assertGreater(escaped, 0)
        self.assertGreater(expired, 0)

    def test_anchored_cannot_move(self):
        """An anchored creature's move is refused alike."""
        for seed in SEEDS:
            state = scene(seed, dict(BIND, dc=40), hobs=([5, 0, 0],), escape=False)
            sim, _ = r.step(copy.deepcopy(state), {"main": "Snare"})
            if "entangled" not in sim["units"][1]:
                continue
            plan = {"main": "pass", "move": [10, 0, 0]}
            expected = refusal(r.step, copy.deepcopy(sim), plan)
            with bridge.native(self.exe, "replay"):
                actual = refusal(bridge.turn, with_tape(copy.deepcopy(sim), []), plan)
            self.assertEqual(expected, ("held movement", True))
            self.assertEqual(actual[0], expected[0])
            return
        self.fail("no seed entangled the hobgoblin")

    def test_half_speed(self):
        """Not anchored: half speed. 15 feet is legal, 20 is refused alike."""
        state = with_tape(scene(1, LOOSE, hobs=([5, 0, 0],), escape=False), [{"main": "Snare"}])
        sim, _ = r.step(copy.deepcopy(state), {"main": "Snare"})
        self.assertIn("entangled", sim["units"][1])
        far = {"main": "pass", "move": [25, 0, 0]}
        expected = refusal(r.step, copy.deepcopy(sim), far)
        self.assertEqual(expected, ("movement exceeds speed", True))
        with bridge.native(self.exe, "replay"):
            self.assertEqual(refusal(bridge.turn, copy.deepcopy(sim), far)[0], expected[0])
        self.parity(scene(1, LOOSE, hobs=([5, 0, 0],), escape=False),
                    [{"main": "Snare"}, {"main": "pass", "move": [20, 0, 0]}, {"main": "pass"},
                     {"main": "pass", "toward": [60, 0, 0]}])

    def test_effect_grapple(self):
        """An opposed grapple check grapples; each later evoker turn start
        the effect checks again and its pulse lands on a success; the target
        escapes on an opposed grapple check it wins."""
        plans = [{"main": "Snare"}, {}] + [{"main": "pass"}, {}] * 5
        contests = pulses = escapes = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, GRASP, hobs=([5, 0, 0],)), plans)
                for e in events(logs):
                    contests += e.get("contest") == "entangle"
                    pulses += e.get("effect") == "energy" and e.get("target") == 1
                    escapes += "escape" in e and "opposed" in e
        self.assertGreater(contests, 0)
        self.assertGreater(pulses, 0)
        self.assertGreater(escapes, 0)

    def test_area_reentangles_and_ends_with_it(self):
        """In a persistent area: each later pulse tries again on a creature
        not entangled (an entangled one rolls nothing), and an entanglement
        it laid ends at its owner's first turn start after the area."""
        plans = ([{"main": "Snare"}, {}, {}] + [{"main": "pass"}, {}, {}] * 4)
        ended = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, area()), plans)
                for state, log in logs:
                    for u in state["units"][1:]:
                        if "entangled" in u:
                            self.assertEqual(u["entangled"]["zone"], 0)
                            self.assertIsNone(u["entangled"]["left"])
                            self.assertLessEqual(log["round"], 3)
                    ended += sum("entangle_ended" in e for e in log["events"] if log["actor"] == 0)
        self.assertGreater(ended, 0)

    def test_area_reentangles_after_a_short_record(self):
        """A one-round record laid by a longer area ends at the evoker's turn
        start and the area's pulse lays it again in the same turn: the
        reference pops the record and adds it back after the unit's dreams,
        and the kernel's "entangled_last" tells the bridge so."""
        plans = [{"main": "Snare"}, {}, {}] + [{"main": "pass"}, {}, {}] * 4
        again = 0
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, area(rounds=6, effects=(
                    dict(PLANTS, rounds=1, dc=30),))), plans)
                for _, log in logs:
                    kinds = [("ended" if "entangle_ended" in e else "laid")
                             for e in log["events"]
                             if "entangle_ended" in e or e.get("effect") == "entangle"]
                    again += log["actor"] == 0 and "ended" in kinds and "laid" in kinds
        self.assertGreater(again, 0)

    def test_absent_source_still_runs_out(self):
        """A source that is down no longer acts, but its entanglement still
        counts down on its absent turns and ends; its grapple checks stop."""
        for rule in (dict(BIND, dc=40, rounds=2), dict(GRASP, rounds=2)):
            ended = 0
            for seed in SEEDS:
                with self.subTest(rule=rule["group"], seed=seed):
                    state = scene(seed, rule, hobs=([5, 0, 0],), ally=True)
                    sim, _ = r.step(state, {"main": "Snare"})
                    if "entangled" not in sim["units"][2]:
                        continue
                    sim["units"][0]["native"]["hp"] = -30
                    logs = self.parity(sim, [{"main": "pass"}, {}] + [{}, {"main": "pass"}, {}] * 2)
                    for _, log in logs:
                        self.assertFalse(log["actor"] == 0 and any(
                            e.get("contest") == "entangle" for e in log["events"]))
                        ended += any("entangle_ended" in e for e in log["events"])
                    self.assertNotIn("entangled", logs[-1][0]["units"][2])
            self.assertGreater(ended, 0)

    def test_partial_save(self):
        """Web-like: a failed Reflex save anchors, a successful one leaves the
        creature entangled but free to move."""
        kinds = set()
        for seed in SEEDS:
            with self.subTest(seed=seed):
                logs = self.parity(scene(seed, area(effects=(WEB,), radius=20)),
                                   [{"main": "Snare"}, {}, {}, {"main": "pass"}])
                for e in events(logs):
                    if e.get("effect") == "entangle":
                        kinds.add(e["anchored"])
        self.assertEqual(kinds, {True, False})

    def test_every_combatant_breaks_free(self):
        """No release rule and no ability scores (the control card as
        written): the entanglement still lands with its Dexterity penalty on
        the modifier the card's initiative carries, and the creature breaks
        free with Break Free, chosen or by its own choice when nothing is in
        its reach."""
        broke = chose = 0
        for seed in SEEDS:
            for chosen in (True, False):
                with self.subTest(seed=seed, chosen=chosen):
                    # A hobgoblin in reach breaks free when told to; one
                    # with no foe in reach, by its own choice.
                    first = {"main": "Break Free"} if chosen else {}
                    plans = [{"main": "Snare"}, first] + [{"main": "pass"}, {}] * 3
                    hob = [5, 0, 0] if chosen else [15, 0, 0]
                    state = scene(seed, dict(BIND, dc=40), hobs=(hob,), escape=False, scores=False)
                    if "entangled" not in r.step(copy.deepcopy(state), plans[0])[0]["units"][1]:
                        continue  # a natural 20 on the save
                    logs = self.parity(state, plans)
                    for state, log in logs:
                        for k, u in enumerate(state["units"][1:], 1):
                            rows = [m for m in u["mods"] if m["stat"] == "dex"]
                            self.assertEqual([m["value"] for m in rows],
                                             [-4] if "entangled" in u else [])
                            if rows:
                                turn = r.Turn(copy.deepcopy(state))
                                self.assertEqual(turn.ability(k, "dex"), -2)
                        for e in log["events"]:
                            self.assertNotIn("not_applied", e)
                            if "escape" in e and "check" in e:
                                broke += e["escape"] >= e["dc"]
                                chose += not chosen
        self.assertGreater(broke, 0)
        self.assertGreater(chose, 0)

    def test_break_free_only_while_entangled_with_a_way_out(self):
        state = scene(0, BIND, hobs=([5, 0, 0],), escape=False, scores=False)
        with self.assertRaisesRegex(ValueError, "Break Free"):
            r.step(copy.deepcopy(state), {"main": "Break Free"})
        state["units"][1]["entangled"] = dict(anchored=True, group="goo", left=2, source=0)
        self.assertNotIn(a.BREAK_FREE, a.with_break_free(state["sheets"][1]["rules"],
                                                         state["units"][1]))
        state["units"][1]["entangled"]["escape"] = {"str": 15}
        self.assertIn(a.BREAK_FREE, a.with_break_free(state["sheets"][1]["rules"],
                                                      state["units"][1]))
        # A sheet's own release rule is the way out; none is added.
        own = scene(0, BIND, hobs=([5, 0, 0],))
        own["units"][1]["entangled"] = dict(anchored=True, escape={"str": 15}, group="g",
                                            left=2, source=0)
        rules = own["sheets"][1]["rules"]
        self.assertIs(a.with_break_free(rules, own["units"][1]), rules)

    def test_dex_part_not_applied_without_any_dexterity(self):
        """A card with neither a Dexterity score nor an initiative: the
        attack penalty lands, the Dexterity one is recorded as not applied."""
        state = scene(0, dict(BIND, dc=40), hobs=([5, 0, 0],), escape=False, scores=False)
        del state["sheets"][1]["card"]["initiative"]
        logs = self.parity(state, [{"main": "Snare"}])
        skipped = [e for e in events(logs) if "not_applied" in e]
        self.assertEqual(skipped, [dict(actor=0, target=1, effect="mod", stat="dex",
                                        not_applied="missing base score")])
        after = logs[-1][0]["units"][1]
        self.assertIn("entangled", after)
        self.assertEqual([(m["stat"], m["value"]) for m in after["mods"]], [("accuracy", -2)])

    def test_kernel_refuses_a_malformed_entanglement(self):
        state = with_tape(scene(1, BIND), [])
        state["sheets"][0]["rules"]["Snare"]["effects"][0]["escape"] = {"wis": 10}
        with bridge.native(self.exe, "replay"), self.assertRaises(bridge.Unsupported) as caught:
            bridge.turn(copy.deepcopy(state), {"main": "Snare"})
        self.assertEqual(str(caught.exception), "entangle record on Snare")


class Validation(unittest.TestCase):
    def test_shapes(self):
        pools = {}
        for good in (BIND, LOOSE, GRASP, PLANTS, WEB,
                     {k: v for k, v in GRASP.items() if k != "pulse"}, area(), area(effects=(WEB,))):
            a.validate_effect(good, pools)
        bad = [
            dict(BIND, target="self"),
            dict(BIND, rounds=0),
            dict(BIND, escape={}),
            dict(BIND, escape={"wis": 10}),
            dict(BIND, escape={"str": 0}),
            dict(BIND, anchored="yes"),
            dict(BIND, half=True),
            dict(BIND, pulse=GRASP["pulse"]),
            dict(BIND, group=""),
            dict(LOOSE, partial={"anchored": False}),
            dict(WEB, partial={}),
            dict(WEB, partial={"rounds": 2}),
            dict(GRASP, escape={"str": 10}),
            dict(GRASP, anchored=True),
            dict(GRASP, grapple="12"),
            dict(BIND, zone=0),
        ]
        for e in bad:
            with self.subTest(e=e), self.assertRaises(ValueError):
                a.validate_effect(e, pools)

    def test_zone_record(self):
        zone = dict(min=[-5, -5, -5], max=[5, 5, 5], tags=[], start=1, end=2, radius=5,
                    owner=0, effects=[PLANTS])
        terrain.validate([zone])

    def test_immobile(self):
        self.assertTrue(a.immobile({"held_by": 0}))
        self.assertTrue(a.immobile({"entangled": {"anchored": True}}))
        self.assertTrue(a.immobile({"entangled": {"grapple": 3}}))
        self.assertFalse(a.immobile({"entangled": {"anchored": False}}))
        self.assertTrue(a.grappled({"entangled": {"grapple": 3}}))
        self.assertFalse(a.grappled({"entangled": {"anchored": True}}))


if __name__ == "__main__":
    unittest.main()
