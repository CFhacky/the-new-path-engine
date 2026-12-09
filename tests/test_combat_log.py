"""Combat log and replayable trace from one recorded execution.

The pit sample is a live Arik and Rilvyr exchange: attacks, GURPS active
defenses, a reaction that spends a pool, hit-point changes and two rejected
declarations. Replay re-runs every declaration against the retained dice and
compares each event, so the tests also check that a changed die, a changed
rule, a surplus die and a changed rejected attempt are each reported at the
first divergent event with its dice cursor.
"""

import copy
import json
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts")]
import combat_log as cl  # noqa: E402
import roster as r  # noqa: E402

SAMPLE = ROOT / "migration" / "combat_log"
TRACE, INITIAL = None, None


def setUpModule():
    global TRACE, INITIAL
    TRACE, _, INITIAL = cl.sample(extra=cl.SAMPLE_REJECTIONS, step=cl.r.step)


def events(trace):
    return [
        x["event"]
        for a in trace["attempts"] if a["kind"] == "turn"
        for x in a["events"] if "event" in x
    ]


class Exchange(unittest.TestCase):
    def test_sample_holds_attack_active_defense_reaction_and_state_change(self):
        found = events(TRACE)
        attacks = [e for e in found if "attacker" in e]
        self.assertTrue(any(e.get("defense_rolled") and e.get("defended") for e in attacks))
        hits = [e for e in attacks if e["damage_dealt"] and not e["defended"]]
        self.assertTrue(hits)
        reaction = [e for e in found if e.get("ability") == "narrow response"]
        self.assertEqual(reaction[0]["cost"], {"return": 1})
        changed = [
            x["changes"]
            for a in TRACE["attempts"] if a["kind"] == "turn"
            for x in a["events"]
        ]
        self.assertTrue(any("Rilvyr.hp" in c for c in changed))
        self.assertTrue(any("Arik.left.return" in c for c in changed))

    def test_a_ray_stopped_by_spell_resistance_reads_without_damage(self):
        # fused_round returns this record when the ray's caster level check
        # fails after the defense: it has no damage and no target_hp_after.
        event = {"attacker": "Arik", "target": "Balor", "label": "", "d20_raw": 18, "to_hit_mod": 5,
                 "d20_total": 23, "target_ac": 9, "hit_chassis": True, "confirmed_crit": False,
                 "active_defense": "Dodge", "defense_rolled": True, "defense_total": 7, "defense_target": 0,
                 "defended": False, "result": "negated after defense", "damage_dealt": 0}
        self.assertEqual(cl.line({}, {"event": event}),
                         "Arik → Balor: attack — 18+5=23 vs AC 9: hit; Dodge 7 vs 0: failed; "
                         "stopped by spell resistance")
        self.assertEqual(cl.line({}, {"event": dict(event, defense_rolled=False, confirmed_crit=True)}),
                         "Arik → Balor: attack — 18+5=23 vs AC 9: hit; critical; stopped by spell resistance")

    def test_rejections_consume_no_dice_or_resources(self):
        clean, costly = [a for a in TRACE["attempts"] if a["kind"] == "rejected"]
        self.assertEqual(clean["reason"], "illegal main action Rend (holding target)")
        self.assertEqual(clean["dice_drawn_in_discarded_copy"], [])
        # The form change before the refusal rolls and spends in the copy only.
        self.assertEqual(len(costly["dice_drawn_in_discarded_copy"]), 5)
        self.assertEqual(costly["discarded_changes"]["Arik.left.souls"], [3, 2])
        for a in (clean, costly):
            self.assertEqual((a["dice_consumed"], a["cursor"]), (0, 0))
            self.assertTrue(a["committed_state_unchanged"])
        first = next(a for a in TRACE["attempts"] if a["kind"] == "turn")
        self.assertEqual(first["cursor"], 0)
        self.assertEqual(TRACE["tape"][: len(first["dice"])], first["dice"])

    def test_dice_cover_the_tape_once_in_order(self):
        turns = [a for a in TRACE["attempts"] if a["kind"] == "turn"]
        flat = [f for a in turns for x in a["events"] for f in x["dice"]]
        self.assertEqual(flat, TRACE["tape"])
        cursor = 0
        for a in turns:
            self.assertEqual(a["cursor"], cursor)
            for x in a["events"]:
                self.assertEqual(x["cursor"], cursor)
                cursor += len(x["dice"])

    def test_markdown_shows_each_die_once_and_one_line_per_action(self):
        text = cl.markdown(TRACE, "sample")
        positions = [int(n) for n in re.findall(r"\(#(\d+)\)", text)]
        self.assertEqual(positions, list(range(len(TRACE["tape"]))))
        self.assertEqual(text.count("<details>"), text.count("</details>"))
        lines = re.findall(r"<summary>(.*?)</summary>", text)
        self.assertTrue(all("\n" not in x for x in lines))
        self.assertTrue(any("Parry" in x and "defended" in x for x in lines))
        self.assertTrue(any("narrow response" in x and "return 1" in x for x in lines))
        self.assertEqual(sum(x.startswith("<b>Rejected</b>") for x in lines), 2)


class Replay(unittest.TestCase):
    def test_recorded_dice_replay_every_event(self):
        records = sum(len(a["events"]) for a in TRACE["attempts"] if a["kind"] == "turn")
        self.assertEqual(
            cl.replay(TRACE, INITIAL, step=cl.r.step),
            dict(diverged=False, events=records, cursor=len(TRACE["tape"])),
        )

    def test_live_seed_replays_from_its_retained_dice(self):
        setup = dict(cl.SAMPLE, seed=cl.live_seed())
        trace, _, initial = cl.record(
            cl.pit_state(setup), cl.pit_planner(setup["mode"], 4), setup=setup, step=cl.r.step
        )
        self.assertFalse(cl.replay(trace, initial, step=cl.r.step)["diverged"])

    def first_attack(self):
        for k, a in enumerate(TRACE["attempts"]):
            for j, x in enumerate(a.get("events", [])):
                if x["dice"] and "attacker" in x.get("event", {}):
                    return k, j, x
        self.fail("no attack with dice")

    def test_changed_die_reports_its_event_and_cursor(self):
        k, j, x = self.first_attack()
        bad = copy.deepcopy(TRACE)
        n, v = bad["tape"][x["cursor"]]
        bad["tape"][x["cursor"]] = [n, v % n + 1]
        result = cl.replay(bad, INITIAL, step=cl.r.step)
        self.assertTrue(result["diverged"])
        self.assertEqual((result["attempt"], result["cursor"]), (k, x["cursor"]))
        self.assertEqual(result["path"][0], "dice")

    def test_changed_rule_reports_the_first_divergent_event(self):
        def harder(state, plan):
            if state["index"] == 2:
                state = copy.deepcopy(state)
                state["units"][1]["mods"].append(
                    dict(stat="ac", value=5, group="test.harder", until="encounter", expiry=99)
                )
            return r.step(state, plan)

        result = cl.replay(TRACE, INITIAL, step=harder)
        self.assertTrue(result["diverged"])
        turn = TRACE["attempts"][result["attempt"]]
        self.assertEqual(turn["kind"], "turn")
        self.assertEqual(turn["actor"], "Arik")
        self.assertIn(result["path"][0], ("event", "changes"))
        self.assertEqual(result["cursor"], result["expected"]["cursor"])

    def test_surplus_die_and_changed_rejection_diverge(self):
        bad = copy.deepcopy(TRACE)
        bad["tape"].append([20, 3])
        self.assertEqual(cl.replay(bad, INITIAL, step=cl.r.step)["error"], f"unused dice at {len(TRACE['tape'])}")
        bad = copy.deepcopy(TRACE)
        costly = [a for a in bad["attempts"] if a["kind"] == "rejected"][1]
        costly["dice_drawn_in_discarded_copy"][1][1] = 1
        result = cl.replay(bad, INITIAL, step=cl.r.step)
        self.assertTrue(result["diverged"])
        self.assertEqual(result["cursor"], 0)

    def test_committed_samples_replay_and_render(self):
        for stem, (title, _) in cl.SAMPLES.items():
            with self.subTest(stem):
                trace = json.loads((SAMPLE / f"{stem}.trace.json").read_text(encoding="utf8"))
                build = cl.BUILDERS[trace["setup"]["fixture"]]
                self.assertFalse(cl.replay(trace, build(trace["setup"]), step=cl.r.step)["diverged"])
                command = f"python scripts/combat_log.py verify migration/combat_log/{stem}.trace.json"
                self.assertEqual(
                    (SAMPLE / f"{stem}.md").read_text(encoding="utf8"),
                    cl.markdown(trace, title, command),
                )

    def test_passing_sample_fires_where_the_mover_enters_reach(self):
        trace = json.loads((SAMPLE / "passing-0.trace.json").read_text(encoding="utf8"))
        turn = [a for a in trace["attempts"] if a["kind"] == "turn"][1]
        entry = next(x for x in turn["events"] if "interrupt" in x.get("event", {}))
        self.assertEqual(entry["changes"]["Evoker.position"], [[0, 4, 0], [7.0, 4.0, 0.0]])

    def test_interrupt_sample_loses_the_spell_to_the_readied_attack(self):
        trace = json.loads((SAMPLE / "interrupt-7.trace.json").read_text(encoding="utf8"))
        found = events(trace)
        self.assertEqual(next(e for e in found if "ready" in e)["ready"]["when"], "Magic Missile")
        check = next(e for e in found if "concentration" in e)
        self.assertLess(check["concentration"], check["dc"])
        self.assertIn(dict(actor=0, cancelled="Magic Missile", reason="concentration"), found)
        rejected = [a for a in trace["attempts"] if a["kind"] == "rejected"]
        self.assertEqual([a["reason"] for a in rejected],
                         ["movement exceeds speed", "hybrid Dodge unresolved for Hobgoblin Warrior"])
        for a in rejected:
            self.assertTrue(a["committed_state_unchanged"])


@unittest.skipUnless(
    os.environ.get("NEW_PATH_RETSU_JOURNAL"), "private Retsu rehearsal journal not supplied"
)
class Retsu(unittest.TestCase):
    def test_scripted_retsu_playback_replays_and_locates_a_changed_die(self):
        trace, final, initial, step = cl.retsu(os.environ["NEW_PATH_RETSU_JOURNAL"])
        self.assertEqual([u["native"]["hp"] for u in final["units"]], [270, -2, 270])
        self.assertEqual(cl.replay(trace, initial, step),
                         dict(diverged=False, events=112, cursor=230))
        bad = copy.deepcopy(trace)
        n, v = bad["tape"][100]
        bad["tape"][100] = [n, v % n + 1]
        result = cl.replay(bad, initial, step)
        self.assertTrue(result["diverged"])
        self.assertLessEqual(result["cursor"], 100)


if __name__ == "__main__":
    unittest.main()
