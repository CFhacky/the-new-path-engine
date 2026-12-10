"""The two FFG Autosanguine versions heal through a real rest handoff."""
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import fight
from native_gate import NATIVE, kernel
from scripts import encounter_handoff


@unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
class Autosanguine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))

    def fixture(self, edition):
        name = "hobgoblin"
        if edition:
            name += "+tr-autosanguine-from-" + fight.slug(edition + " Core Rulebook") + "-wh40krp-talent"
        scout, scout_actor = fight.sheet(name, {})
        foe, foe_actor = fight.sheet("dire-rat", {})
        scout["card"].update(hp=60, max_hp=60)
        scout_actor.update(id="Scout", team="a", position=[0, 0, 0])
        foe_actor.update(id="Rat", team="b", position=[5, 0, 0])
        state = fight.r.start([scout, foe], [scout_actor, foe_actor], 0, scoped=True)
        state["order"] = [0, 1]
        state["units"][0]["native"].update(hp=10, crippled=["Arm/Weapon Hand"])
        return state

    def test_qualified_editions_heal_only_after_rest(self):
        cases = [(None, 8, False, 14), ("Dark Heresy", 8, False, 18),
                 ("Rogue Trader", 8, False, 18), ("Dark Heresy", 24, True, 26),
                 ("Rogue Trader", 4, False, 10)]
        for edition, hours, bed, hp in cases:
            with self.subTest(edition=edition, hours=hours, bed=bed):
                state = self.fixture(edition)
                trace, after, initial = fight.combat_log.record(
                    state, lambda *_: [{"main": "pass", "swift": "pass"}], limit=1)
                self.assertEqual(after["units"][0]["native"]["hp"], 10)
                record = encounter_handoff.export(trace, initial, after, authority="simulation",
                                                  encounter="Autosanguine verification")
                entry = encounter_handoff.actors(record)["Scout"]
                self.assertEqual(entry.get("natural_healing_rate", 1), 2 if edition else 1)
                encounter_handoff.intervene(record, kind="rest", actor="Scout", by="fixture GM",
                                             note="Declared rest between encounters",
                                             level=4, hours=hours, bed=bed)
                opener = self.fixture(edition)
                joined = encounter_handoff.load(record, opener, authority="simulation")
                native = joined["units"][0]["native"]
                self.assertEqual(native["hp"], hp)
                self.assertEqual(native["crippled"], ["Arm/Weapon Hand"])
