"""The two FFG Autosanguine versions heal through a real rest handoff."""
import json
import os
from pathlib import Path
import sys
import tempfile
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

    @staticmethod
    def recorded(state, encounter):
        trace, after, initial = fight.combat_log.record(
            state, lambda *_: [{"main": "pass", "swift": "pass"}], limit=1)
        opening, final = encounter_handoff.committed(trace, initial)
        return encounter_handoff.export(trace, opening, final, authority="simulation",
                                        encounter=encounter)

    @staticmethod
    def regeneration(record, hours, **detail):
        facts = dict(system="GURPS", viable=True, source="Fixture clock and viability record", hours=hours)
        encounter_handoff.intervene(record, actor="Scout", by="fixture GM", kind="rest",
                                    note="GM measured this interval", **(facts | detail))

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

    def test_gurps_carries_eight_hours_through_save_load_and_replay(self):
        for edition in ("Dark Heresy", "Rogue Trader"):
            with self.subTest(edition=edition), tempfile.TemporaryDirectory() as directory:
                state = self.fixture(edition)
                state["units"][0]["native"]["nonlethal"] = 3
                state["units"][0]["fatigue"] = 2
                first = self.recorded(state, "before eight hours")
                self.regeneration(first, 8)
                path = encounter_handoff.save(first, Path(directory) / "handoff.json")
                saved = json.loads(path.read_text(encoding="utf8"))
                next_state = encounter_handoff.load(saved, self.fixture(edition), authority="simulation")
                self.assertEqual(next_state["units"][0]["native"]["hp"], 10)
                self.assertEqual(next_state["units"][0]["gurps_regeneration_hours"], 8)
                later = self.recorded(next_state, "before four hours")
                carried = encounter_handoff.actors(later)["Scout"]["gurps_regeneration"]
                self.assertEqual((carried["elapsed_hours"], carried["interval_hours"]), (8, 12))
                self.regeneration(later, 4)
                finished = encounter_handoff.load(later, self.fixture(edition), authority="simulation")
                unit = finished["units"][0]
                self.assertEqual(unit["native"]["hp"], 11)
                self.assertEqual(unit["native"]["nonlethal"], 3)
                self.assertEqual(unit["native"]["crippled"], ["Arm/Weapon Hand"])
                self.assertEqual(unit["fatigue"], 2)
                self.assertNotIn("gurps_regeneration_hours", unit)
                self.assertEqual(encounter_handoff.actors(later)["Scout"]["injury"]["hp"], 10)

    def test_gurps_recovery_caps_hp_and_drops_credit_at_full_health(self):
        state = self.fixture("Dark Heresy")
        state["units"][0]["native"]["hp"] = 59
        record = self.recorded(state, "near maximum HP")
        self.regeneration(record, 32)
        recovered = encounter_handoff.actors(encounter_handoff.resolved(record))["Scout"]
        self.assertEqual(recovered["injury"]["hp"], 60)
        self.assertEqual(recovered["gurps_regeneration"]["elapsed_hours"], 0)
        encounter_handoff.intervene(record, actor="Scout", by="fixture GM", kind="adjust",
                                    note="A later independent injury", field="hp", value=59)
        self.regeneration(record, 4)
        later = encounter_handoff.actors(encounter_handoff.resolved(record))["Scout"]
        self.assertEqual(later["injury"]["hp"], 59)
        self.assertEqual(later["gurps_regeneration"]["elapsed_hours"], 4)

    def test_gurps_requires_measured_time_viability_and_the_original_source(self):
        record = self.recorded(self.fixture("Dark Heresy"), "valid declarations")
        for invalid, error in (({"viable": False}, "confirmed viability"),
                               ({"source": ""}, "elapsed-time source"),
                               ({"level": 4}, "3.5e rest fields"),
                               ({"system": "both"}, "3.5e or GURPS")):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, error):
                self.regeneration(record, 8, **invalid)
        with self.assertRaisesRegex(ValueError, "rest needs hours"):
            self.regeneration(record, 0)
        with self.assertRaisesRegex(ValueError, "regeneration trait"):
            self.regeneration(self.recorded(self.fixture(None), "control"), 8)
        self.assertEqual(record["interventions"], [])
        self.regeneration(record, 8)
        with self.assertRaisesRegex(ValueError, "changed GURPS regeneration trait"):
            encounter_handoff.load(record, self.fixture("Rogue Trader"), authority="simulation")

    def test_gurps_can_heal_a_confirmed_survivor_but_cannot_raise_the_dead(self):
        for hp in (0, -300):
            with self.subTest(hp=hp):
                record = self.recorded(self.fixture("Rogue Trader"), "viability boundary")
                encounter_handoff.intervene(record, actor="Scout", by="fixture GM", kind="adjust",
                                            note="Separate documented injury", field="hp", value=hp)
                if hp == -300:
                    with self.assertRaisesRegex(ValueError, "cannot heal a dead actor"):
                        self.regeneration(record, 12)
                else:
                    self.regeneration(record, 12)
                    done = encounter_handoff.actors(encounter_handoff.resolved(record))["Scout"]
                    self.assertEqual(done["injury"]["hp"], 1)
