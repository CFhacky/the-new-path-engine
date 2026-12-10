"""Exercise all three Armour-Monger editions on a source-qualified worn layer."""

import copy
import json
import os
from pathlib import Path
import tempfile
import unittest

from test_40k_psychic_focus import OW, CAST, fight, kernel, NATIVE
from test_characters import card


POINTS = dict(head=0, arms=3, body=5, legs=8)
EDITIONS = (("black-crusade", 2), ("deathwatch", 2), ("only-war", 1))


def wearer(folder, *, armour=True):
    path = Path(folder) / "Wearer.json"
    raw = dict(name="Guard", system="35", hp=100, dr=8, ac=12, defense=7, initiative=0, bab=2,
               reviewed=True, abilities={"Strike": dict(time="main", effects=[dict(op="profile", accuracy=3, dice="1d6")])})
    if armour:
        raw["armour"] = dict(points=POINTS, table="40k")
    path.write_text(json.dumps(raw), encoding="utf8")
    return str(path)


def service(path, edition, minutes):
    selector = f"tr-armour-monger-from-{edition}-core-rulebook-wh40krp-talent"
    return fight.sheet(f"{path}+{selector}={minutes}", {})[0]


class ArmourService(unittest.TestCase):
    def test_per_edition_daily_threshold_updates_all_and_only_covered_locations(self):
        with tempfile.TemporaryDirectory() as folder:
            path = wearer(folder)
            for edition, bonus in EDITIONS:
                with self.subTest(edition=edition):
                    before = service(path, edition, 59)["card"]
                    after = service(path, edition, 60)["card"]
                    self.assertEqual((before["dr"], before["armour"]["points"]), (8, POINTS))
                    self.assertEqual(after["dr"], 8 + bonus)
                    self.assertEqual(after["armour"]["points"], dict(head=0, arms=3 + bonus, body=5 + bonus, legs=8 + bonus))
                    record = after["noncombat"]["Armour-Monger"]
                    self.assertEqual(record["fields"]["service_applied"], bonus)
                    fight.translated.apply_armour_service(after)
                    self.assertEqual(after["dr"], 8 + bonus)
            self.assertEqual(fight.sheet(path, {})[0]["card"]["dr"], 8)

    def test_unworn_armour_does_not_gain_the_wearers_protection(self):
        with tempfile.TemporaryDirectory() as folder:
            naked = service(wearer(folder, armour=False), "deathwatch", 60)["card"]
            self.assertNotIn("armour", naked)
            self.assertEqual(naked["dr"], 8)
            self.assertEqual(naked["noncombat"]["Armour-Monger"]["fields"]["service_applied"], 0)

    def test_compiled_gurps_sheet_uses_armour_points_without_changing_ac(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(wearer(folder))
            raw = json.loads(source.read_text(encoding="utf8"))
            overlay = {key: raw.pop(key) for key in ("dr", "ac", "defense", "initiative", "bab")}
            overlay["hp"] = 100
            raw.update(system="gurps4", attributes=dict(dx=12, ht=12))
            source.write_text(json.dumps(raw), encoding="utf8")
            overlay_path, compiled_path = Path(folder) / "Overlay.json", Path(folder) / "Reviewed.json"
            overlay_path.write_text(json.dumps(overlay), encoding="utf8")
            compiled = fight.characters.compile_files([source], overlay_path)
            self.assertTrue(compiled["ready"], compiled["errors"])
            compiled_path.write_text(json.dumps(compiled), encoding="utf8")
            after = service(str(compiled_path), "only-war", 60)["card"]
            self.assertEqual(after["system"], "gurps4")
            self.assertEqual((after["ac"], after["dr"], after["armour"]["points"]["body"]), (12, 9, 6))

    @unittest.skipUnless(NATIVE, "Rust toolchain unavailable")
    def test_real_focus_does_not_remove_extra_toughness_or_add_protection_to_the_head(self):
        os.environ.setdefault("NEW_PATH_KERNEL", str(kernel()))
        caster = card("Psyker", hp=60, characteristics={"wp": 55}, abilities={
            "Cast": {"translated_focus": "Assail", "book": OW, "params": {"psy_rating": 5}},
        })
        actors = [dict(id="Psyker", team="a", position=[0, 0, 0]),
                  dict(id="Guard", team="b", position=[30, 0, 0])]
        with tempfile.TemporaryDirectory() as folder:
            path = wearer(folder)
            for minutes, loc, soak, hp in ((59, 50, 6, 94), (60, 50, 8, 96), (60, 5, 3, 91)):
                with self.subTest(minutes=minutes, loc=loc):
                    guard = service(path, "black-crusade", minutes)
                    state = fight.r.start([caster, guard], actors, 0, scoped=True)
                    state.update(order=[0, 1], tape=[[100, 32], [10, 2], [10, 4], [100, loc]], cursor=0)
                    result = fight.kernel_bridge.default_step(copy.deepcopy(state), CAST)
                    self.assertEqual(result, fight.r.step(copy.deepcopy(state), CAST))
                    final, trace = result
                    hit = next(e for e in trace["events"] if "focus_hit" in e)
                    self.assertEqual((hit["dr"], final["units"][1]["native"]["hp"]), (soak, hp))
