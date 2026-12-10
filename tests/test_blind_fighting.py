"""Source edition scope and live concealment for FFG Blind Fighting."""
import copy
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import fight
from native_gate import NATIVE, kernel
from scripts.importers import translated


def concealment(trace, actor):
    events = [step.get("event", {}) for turn in trace["attempts"] for step in turn.get("events", [])]
    return [event["concealment"] for event in events if event.get("actor") == actor
            and "concealment" in event]


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class BlindFighting(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def test_melee_graft_halves_fog_penalty(self):
        selector = "tr-blind-fighting-from-black-crusade-core-rulebook-wh40krp-talent"
        if selector not in fight.addable("tr-"):
            selector = "tr-blind-fighting"
        foe = ["hobgoblin+codex-spell-fog-cloud"]
        fired, _, _, engine = fight.run(["hobgoblin+" + selector], foe, 1)
        self.assertEqual(engine, "Rust kernel")
        reference, _, _, _ = fight.run(["hobgoblin+" + selector], foe, 1, python=True)
        self.assertEqual(fired, reference)
        control, _, _, engine = fight.run(["hobgoblin"], foe, 1)
        self.assertEqual(engine, "Rust kernel")
        self.assertEqual(set(concealment(fired, 0)), {10})
        self.assertEqual(set(concealment(control, 0)), {20})

    def test_edition_specific_ranged_scope(self):
        editions = {"Black Crusade": 20, "Dark Heresy": 10, "Deathwatch": 10,
                    "Only War": 20, "Rogue Trader": 10}
        for book, expected in editions.items():
            with self.subTest(book=book):
                key = translated.row_key("wh40krp_talent", book + " Core Rulebook", "Blind Fighting")
                _, data = translated.table()[key]
                caster, caster_actor = fight.sheet("hobgoblin+codex-spell-acid-arrow", {})
                victim, victim_actor = fight.sheet("dire-rat", {})
                for label, rule in data["rules"].items():
                    fight._add_rule(caster, label, rule, {"omitted": []})
                caster_actor.update(id="Scout", team="a", position=[0, 0, 0])
                victim_actor.update(id="Rat", team="b", position=[5, 0, 0],
                                    dodge_override={"value": 0, "label": "fixture: no hybrid Dodge"})
                state = fight.r.start([caster, victim], [caster_actor, victim_actor], 1, scoped=True)
                state["order"] = [0, 1]
                state["zones"] = [{"min": [-5, -5, -5], "max": [10, 5, 5], "tags": ["obscuring"]}]
                plan = {"main": "Acid Arrow", "target": "Rat"}
                native = fight.kernel_bridge.default_step(copy.deepcopy(state), plan)
                reference = fight.r.step(copy.deepcopy(state), plan)
                self.assertEqual(native, reference)
                chance = [event["concealment"] for event in native[1]["events"] if "concealment" in event]
                self.assertEqual(chance, [expected])
