"""Residual structural refusals on the kernel turn: summons, roster size,
conditional provoking actions, statuses and the dream record.

Each scene steps ``roster.step`` and ``kernel_bridge.turn`` on the same
retained dice and compares the next state and the log turn by turn with
``json.dumps(sort_keys=True)``:

- a caster with two declared summons, cast one after the other, including a
  ``summons`` mapping whose order is not the actor order;
- a caster whose sheet has two summoning rules (roster takes the first);
- rosters of five and six creatures;
- conditional provoking actions (a rule with an opportunity exemption the
  actor holds no receipt for), on the pit's Grasp and monk single;
- statuses other than "disarmed", carried and read by needs_status and
  blocked_status, and the exhibition's opening, which applies "disarmed".

The dream record stays a named refusal: the kernel takes the records the
reference writes (active, engaged, learned, precision, used, round) and
refuses any other shape.
"""

import copy
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "characters"
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(EX)]
import combat_log as cl, kernel_bridge as bridge, roster as r  # noqa: E402
from test_native_combat import NATIVE, kernel  # noqa: E402

CONTROLS = EX / "controls"
SUMMON = "Summon Monster I"
SECOND = "Summon Monster I (test copy)"


def dumps(x):
    return json.dumps(x, sort_keys=True)


def acting(state):
    """The id of the actor whose turn ``state`` is at."""
    tl = state.get("timeline")
    if tl:
        return tl["pending"][0]
    order = state["order"]
    return state["actors"][order[state["index"] % len(order)]]["id"]


def taped(state, choose, limit):
    """``state`` with the retained dice of its reference fight."""
    sim, dice = copy.deepcopy(state), []
    for _ in range(limit):
        if sim["winner"] is not None:
            break
        sim, log = r.step(sim, choose(sim))
        dice += log["dice"]
    out = copy.deepcopy(state)
    out["tape"], out["cursor"] = [list(f) for f in dice], 0
    return out


def sheets(*names):
    import characters

    return [characters.compile_files([CONTROLS / f"{n}.json"]) for n in names]


def summoner(seed, extra_hobs=0, gap=30, hob_hp=1000, rats=2, second_rule=False, rat_ids=None):
    """The evoker with ``rats`` declared dire rats against hobgoblins."""
    names = ["evoker"] + ["dire-rat"] * rats + ["hobgoblin-warrior"] * (1 + extra_hobs)
    reports = sheets(*names)
    if second_rule:
        evoker = reports[0]
        rules = evoker["rules"]
        # A second summoning rule placed first in the sheet's rule order.
        evoker["rules"] = {SECOND: copy.deepcopy(rules[SUMMON]), **rules}
        evoker["castings"] = {SECOND: copy.deepcopy(evoker["castings"][SUMMON]), **evoker["castings"]}
        evoker["card"]["policy"] = [SECOND] + list(evoker["card"]["policy"])
    actors = [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30)]
    for k in range(rats):
        actors.append(dict(id=rat_ids[k] if rat_ids else f"Rat{k + 1}", team="a", position=[gap - 5, 5 * k, 0], summoned_by="Evoker"))
    for k in range(1 + extra_hobs):
        actors.append(dict(id=f"Hob{k + 1}", team="b", position=[gap, 5 * k, 0], speed=30,
                           standard=["Longsword"]))
    state = r.start(reports, actors, seed, scoped=True)
    for k, x in enumerate(state["actors"]):
        if x["id"].startswith("Hob"):
            state["units"][k]["native"]["hp"] = hob_hp
    return state


def casting(rule=SUMMON, times=2):
    """The evoker casts ``rule`` on its first ``times`` turns."""
    def choose(state):
        if acting(state) != "Evoker":
            return {}
        k = state["actors"].index(next(x for x in state["actors"] if x["id"] == "Evoker"))
        return {"main": rule} if state["units"][k]["turns"] < times else {}
    return choose


def hob_duel(seed, n_a, n_b):
    """Hobgoblin warriors, ``n_a`` against ``n_b``, side by side in two lines."""
    reports = sheets(*["hobgoblin-warrior"] * (n_a + n_b))
    actors = [dict(id=f"A{k + 1}", team="a", position=[0, 5 * k, 0]) for k in range(n_a)]
    actors += [dict(id=f"B{k + 1}", team="b", position=[5, 5 * k, 0]) for k in range(n_b)]
    return r.start(reports, actors, seed, scoped=True)


def pit_state(qualified, feat, form, seed):
    import pit

    reports = pit.prepare("measured", "default")
    if not qualified:
        reports[0]["feat_checks"] = [x for x in reports[0]["feat_checks"] if x["name"] != feat]
    state = r.start(reports, pit.actors(reports, 5), seed, True)
    state["order"] = [0, 1]
    state["units"][0]["form"] = form
    return state


def exhibition_state(seed, mode="hold"):
    import abilities as a, sheets as s
    from exhibition import configure

    ar, ri = configure(*(json.loads((EX / (k + ".json")).read_text()) for k in ("arik", "rilvyr")), mode)
    native = json.loads((EX / "rilvyr-native.json").read_text())
    reports = [a.validate(s.compile_sheet(x)) for x in ([ar], [ri, native])]
    actors = [dict(id="Arik", team="a", position=[0, 0, 0]), dict(id="Rilvyr", team="b", position=[5, 0, 0])]
    return r.start(reports, actors, seed, scoped=True)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelSummonsRoster(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def native(self):
        return bridge.native(self.exe, "replay")

    def parity(self, state, choose=lambda s: {}, limit=40, **options):
        """Step both resolvers on the reference's dice; every turn must match.

        ``options`` go to bridge.turn (shared_sheets, ordered); each turn
        feeds the kernel's own returned state into the next.
        """
        state = taped(state, choose, limit)
        a, b, logs = copy.deepcopy(state), copy.deepcopy(state), []
        with self.native():
            for _ in range(limit):
                if a["winner"] is not None:
                    break
                plan = choose(a)
                a, la = r.step(a, plan)
                b, lb = bridge.turn(b, plan, **options)
                self.assertEqual(dumps(la), dumps(lb))
                self.assertEqual(dumps(a), dumps(b))
                logs.append(la)
        self.assertEqual(b["cursor"], len(state["tape"]))
        return a, [e for log in logs for e in log["events"]]

    # ------------------------------------------------------------ summons

    def test_two_pending_summons_from_one_caster(self):
        arrived = 0
        for seed in range(6):
            for gap in (30, 5):
                with self.subTest(seed=seed, gap=gap):
                    final, events = self.parity(summoner(seed, gap=gap), casting(), limit=36)
                    taken = [e["summoning"] for e in events if "summoning" in e]
                    self.assertEqual(taken, ["Rat1", "Rat2"][: len(taken)])
                    arrived += sum("summoned" in e for e in events)
        self.assertGreater(arrived, 6)

    def test_summons_mapping_order_decides_the_casting(self):
        state = summoner(2)
        state["summons"] = dict(reversed(list(state["summons"].items())))
        final, events = self.parity(state, casting(), limit=24)
        self.assertEqual([e["summoning"] for e in events if "summoning" in e], ["Rat2", "Rat1"])

    def test_unordered_turns_keep_the_summons_order(self):
        # Actor order (Zed before Abe) is not sorted order. With
        # ordered=False the state fed back must still carry roster's
        # insertion order, or the next turn's key_order casts Abe first.
        hob_first = 0
        for seed in range(8):
            state = summoner(seed, rat_ids=["Zed", "Abe"])
            self.assertEqual(list(state["summons"]), ["Zed", "Abe"])
            hob_first += acting(state) != "Evoker"
            with self.subTest(seed=seed):
                final, events = self.parity(state, casting(), limit=24, shared_sheets=True, ordered=False)
                taken = [e["summoning"] for e in events if "summoning" in e]
                self.assertEqual(taken, ["Zed", "Abe"][: len(taken)])
                self.assertTrue(taken)
                self.assertEqual(list(final["summons"]), ["Zed", "Abe"])
        self.assertGreater(hob_first, 0)

    def test_the_summoning_rule_that_fired_is_recorded(self):
        for seed in range(4):
            with self.subTest(seed=seed):
                final, events = self.parity(summoner(seed, gap=5, rats=1, second_rule=True),
                                            casting(SUMMON, 1), limit=24)
                # roster.Turn.summon records the rule that fired, not the
                # sheet's first summoning rule.
                self.assertEqual(final["summons"]["Rat1"]["rule"], SUMMON)

    def test_summoning_order_refusals_are_named(self):
        state = summoner(0, rats=1, second_rule=True)
        state["tape"], state["cursor"] = [], 0
        requests = [
            ({"summons": ["Nobody"]}, "key order"),
            ({"summon_rules": [[]]}, "key order"),
            ({"summon_rules": [[SUMMON], [], []]}, "key order"),
            ({"bogus": []}, "key order"),
        ]
        with self.native():
            proc, scope = bridge._backend.get()
            for order, why in requests:
                body = copy.deepcopy(state)
                line = json.dumps(dict(version=1, scope=scope, turn=dict(
                    state=body, plan={"main": SUMMON}, checkpoints=False, key_order=order)))
                print(line, file=proc.stdin, flush=True)
                reply = json.loads(proc.stdout.readline())
                with self.subTest(order=order):
                    self.assertEqual(reply.get("unsupported"), why)
            # Without the sheet order, the rule that fired still names the
            # record: two summoning rules are no longer ambiguous.
            line = json.dumps(dict(version=1, scope=scope, turn=dict(
                state=copy.deepcopy(state), plan={"main": SUMMON}, checkpoints=False)))
            print(line, file=proc.stdin, flush=True)
            reply = json.loads(proc.stdout.readline())
            self.assertNotIn("unsupported", reply)

    def test_a_summon_nested_below_the_rule_is_refused_by_name(self):
        # roster.Turn.summon looks for the summoning rule among the rules'
        # top-level effects only, so a summon nested in a check finds none
        # and the reference stops with a bare StopIteration. Whether such a
        # rule should summon is not the reference's to say: the kernel keeps
        # its named refusal until an owner ruling. (Without key_order the
        # sheet has no single summoning rule and is refused as unordered.)
        state = summoner(0, rats=1)
        self.assertEqual(acting(state), "Evoker")
        state["sheets"][0]["rules"][SUMMON]["effects"] = [
            {"op": "check", "dc": -100, "effects": [{"op": "summon", "duration": 3}]}]
        self.assertEqual(bridge._key_order(state)["summon_rules"][0], [])
        with self.assertRaises(StopIteration):
            r.step(copy.deepcopy(state), {"main": SUMMON})
        with self.native(), self.assertRaises(bridge.Unsupported) as caught:
            bridge.turn(copy.deepcopy(state), {"main": SUMMON})
        self.assertIn("summoning without a summoning rule", str(caught.exception))

    # ------------------------------------------------------------ roster size

    def test_rosters_of_five_and_more(self):
        sizes = []
        for seed in range(4):
            for n_a, n_b in ((3, 2), (3, 3), (4, 4)):
                with self.subTest(seed=seed, size=n_a + n_b):
                    final, _ = self.parity(hob_duel(seed, n_a, n_b), limit=60)
                    sizes.append(len(final["actors"]))
            with self.subTest(seed=seed, summons=True):
                final, events = self.parity(summoner(seed, extra_hobs=2, gap=5, hob_hp=8), casting(), limit=48)
                sizes.append(len(final["actors"]))
        self.assertIn(6, sizes)
        self.assertIn(8, sizes)

    # ------------------------------------------------------------ provoking

    def test_conditional_provoking_actions(self):
        cases = [
            ("Improved Grapple", "talons", dict(main="Grasp", swift="pass"), 56,
             "grapple foe (grab, grapple, damage, or pin)"),
            ("Improved Unarmed Strike", "monk", dict(form="monk", main="monk single", swift="pass"), 55,
             "attack (unarmed)"),
        ]
        for feat, form, plan, seed, action in cases:
            for qualified in (True, False):
                with self.subTest(feat=feat, qualified=qualified):
                    state = pit_state(qualified, feat, form, seed)
                    _, events = self.parity(state, lambda s, p=plan: p if s["index"] == 0 else {}, limit=1)
                    exempt = [e for e in events if "opportunity_exemption" in e]
                    provoked = [e for e in events if e.get("provoked_by_action") == action]
                    self.assertEqual(bool(exempt), qualified)
                    self.assertEqual(bool(provoked), not qualified)

    def test_provoking_rows_follow_the_action_table(self):
        import skill_check

        text = (ROOT / "native" / "src" / "turn.rs").read_text(encoding="utf8")
        casting = re.search(r'const CASTING: &str = "([^"]+)";', text).group(1)

        def rows(name):
            body = re.search(r"const " + name + r": \[&str; \d+\] = \[(.*?)\];", text, re.S).group(1)
            return [quoted or casting for quoted, _ in re.findall(r'"([^"]+)"|(\bCASTING\b)', body)]

        table = {k: v for k, v in skill_check.ACTIONS_TABLE.items() if k != "_source"}
        self.assertEqual(rows("PROVOKING"), [k for k, v in table.items() if v["provokes_aoo"] is True])
        self.assertEqual(rows("PROVOKING_VARIES"), [k for k, v in table.items() if v["provokes_aoo"] == "varies"])

    # ------------------------------------------------------------ statuses

    def test_statuses_other_than_disarmed(self):
        base = cl.duel_state(dict(seed=0))
        carried = copy.deepcopy(base)
        carried["units"][0]["statuses"] = ["handoff test status", "disarmed"]
        blocked = copy.deepcopy(carried)
        blocked["sheets"][0]["rules"]["Longsword"]["blocked_status"] = "handoff test status"
        needed = copy.deepcopy(base)
        needed["sheets"][1]["rules"]["Longsword"]["needs_status"] = "handoff test status"
        needed["units"][1]["statuses"] = ["handoff test status"]
        for name, state in (("carried", carried), ("blocked", blocked), ("needed", needed)):
            for seed in range(3):
                with self.subTest(case=name, seed=seed):
                    state = copy.deepcopy(state)
                    state["seed"] = seed
                    final, events = self.parity(state, limit=12)
                    self.assertIn("handoff test status", [x for u in final["units"] for x in u["statuses"]])
                    if name == "blocked":
                        self.assertFalse(any(e.get("actor") == 0 and "hit_chassis" in e for e in events))

    def test_exhibition_opening_applies_its_status(self):
        # Seed 5 of the exhibition (hold) is a fight in which Rilvyr's
        # Combat Familiarity opening changes Arik's status.
        final, events = self.parity(exhibition_state(5), limit=40)
        changed = [e for e in events if "opening" in e and e.get("changed")]
        self.assertTrue(changed)
        self.assertEqual(changed[0]["opening"], "disarmed")

    # ------------------------------------------------------------ dream state

    def test_dream_records_outside_the_reference_shape_are_refused(self):
        base = cl.duel_state(dict(seed=1))
        base["tape"], base["cursor"] = [], 0
        cases = [
            {"H2": {"active": True, "engaged": False, "used": 0, "round": -1, "mood": "calm"}},
            {"H2": {"active": "yes"}},
            {"H2": {"used": 1.5}},
            {"H2": []},
        ]
        with self.native():
            for dreams in cases:
                state = copy.deepcopy(base)
                state["units"][0]["dreams"] = dreams
                with self.subTest(dreams=dreams), self.assertRaises(bridge.Unsupported) as caught:
                    bridge.turn(state, {})
                self.assertEqual(str(caught.exception), "dream state")
        # The record the reference writes (abilities.Turn.effect dream_call)
        # is in the slice.
        state = cl.duel_state(dict(seed=1))
        state["units"][0]["dreams"] = {"H2": {"active": True, "engaged": False, "used": 0, "round": -1}}
        self.parity(state, limit=6)


if __name__ == "__main__":
    unittest.main()
