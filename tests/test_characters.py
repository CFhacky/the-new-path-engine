"""Anonymous rule tests and scoped Arik/Rilvyr calibration fixtures."""

from pathlib import Path
import copy
import json
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import edition_import as editions
import sheets as s
import characters as cli
import abilities as a

EX = ROOT / "examples" / "characters"


def card(name="A", **changes):
    raw = dict(
        name=name,
        system="35",
        reviewed=True,
        hp=40,
        ac=15,
        dr=0,
        initiative=2,
        defense=10,
        bab=5,
        abilities={
            "base": dict(time="main", effects=[dict(op="profile", accuracy=17, dice="1d6")])
        },
    )
    raw.update(changes)
    return a.validate(s.compile_sheet(raw))


def setup(x, y=None):
    state = a.start([x, y or card("B")], 55)
    state["order"] = [0, 1]
    return state


class Intake(unittest.TestCase):
    def test_overlay_preserves_inventory(self):
        card, _, conflicts = s.combine(
            [dict(features=["A"]), dict(features=["B"])], dict(features=["A"], omitted=["B"])
        )
        self.assertEqual((card["features"], card["omitted"], conflicts), (["A", "B"], ["B"], []))

    def test_calibration(self):
        ar = cli.compile_files([EX / "arik.json"])
        ri = cli.compile_files([EX / "rilvyr.json", EX / "rilvyr-native.json"])
        cli.check_pair([ar, ri], True)
        self.assertEqual(ar["derived"]["class_quarters"], 71)
        self.assertEqual(ar["derived"]["ordinary_iteratives"], [20, 15, 10, 5])
        self.assertEqual(ri["card"]["native_hp"], 20)
        self.assertEqual(ri["card"]["hp"], 228)
        self.assertEqual(ri["card"]["defense"], 16)
        self.assertEqual(ri["card"]["dodge"], 12)
        self.assertEqual(ri["card"]["cp"], 840)
        with self.assertRaises(ValueError):
            cli.check_pair([ar, ri], False)
        for seed in range(20):
            state = a.start([ar, ri], seed)
            state["omitted_lethal_triggers"] = {
                "Arik": {
                    "Death Throes": "non-spatial calibration has no approved save or targets"
                }
            }
            for _ in range(120):
                if state["winner"] is not None:
                    break
                state, _ = a.step(state)
            self.assertGreater(state["index"], 0)

    def test_foreign_totals(self):
        for system in set(s.SYSTEMS) - {"35", "hybrid"}:
            r = card(system=system)
            self.assertFalse(r["ready"], system)
            self.assertNotIn("hp", r["card"])
        r = card(system="5e", skills={"Insight": 10}, stat_mod=4, class_level=9)
        self.assertEqual(r["suggestions"]["class_level_dc"], 18)
        self.assertEqual(r["suggestions"]["skill_destinations"]["Insight"], "Sense Motive")
        r = card(system="adnd2", ac_base=20, descending_ac=2, thac0=14)
        self.assertEqual(r["suggestions"]["ascending_ac"], 18)
        self.assertNotIn("bab", r["card"])

    def test_native_inverse(self):
        r = card(system="gurps4", attributes={"dx": 17, "ht": 15}, skills={"Test": 16})
        self.assertEqual(r["inverse_ranges"]["dex"], [24, 25])
        self.assertEqual(r["inverse_ranges"]["d20_skill_totals"]["Test"], [21, 24])
        self.assertNotIn("level", r["card"])

    def test_conflict(self):
        self.assertTrue(s.compile_sheet([{"hp": 1}, {"hp": 2}])["changes"])
        self.assertIn("conflicting hp", s.compile_sheet([{"hp": 1}, {"hp": 2}])["errors"])
        self.assertNotIn(
            "conflicting hp", s.compile_sheet([{"hp": 1}, {"hp": 2}], {"hp": 3})["errors"]
        )
        with self.assertRaises(ValueError):
            s.decode('{"hp":3,"hp":4}')

    def test_docx_cost_is_not_defense(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "a.docx"
            with zipfile.ZipFile(p, "w") as z:
                z.writestr(
                    "word/document.xml",
                    '<w:document xmlns:w="urn:w"><w:body><w:p>HP 228</w:p><w:tbl><w:tr><w:tc>Entry</w:tc><w:tc>CP</w:tc></w:tr><w:tr><w:tc>Dodge</w:tc><w:tc>10</w:tc></w:tr></w:tbl></w:body></w:document>',
                )
            obj, _ = s.read(p)
            self.assertEqual(obj["hp"], 228)
            self.assertNotIn("dodge", obj)

    def test_layout(self):
        x = editions.map_export(
            {"stats": [{"v": 7}]},
            {"system": "pf2", "fields": {"attributes.str": ["stats", 0, "v"]}},
        )
        self.assertEqual(x["attributes"]["str"], 7)

    def test_unmapped(self):
        self.assertFalse(card(features=["Unknown"])["ready"])
        self.assertFalse(card(abilities={"x": "Missing"})["ready"])
        self.assertFalse(card(reviewed=False)["ready"])
        self.assertFalse(
            card(abilities={"x": dict(time="main", effects=[dict(op="exec")])})["ready"]
        )
        self.assertFalse(card(features=["Legendary Resistance"])["ready"])

    def test_equipment(self):
        kit = dict(slot="a", pools={"image": {"max": 1}}, abilities={"Afterimage": "Afterimage"})
        r = card(equipment={"one": kit}, loadout=["one"])
        self.assertTrue(r["ready"])
        self.assertIn("Afterimage", r["rules"])
        self.assertFalse(card(equipment={"one": kit, "two": kit}, loadout=["one", "two"])["ready"])

    def test_carried_inventory_is_non_executable_and_fail_closed(self):
        receipt = {
            "name": "Pinned inventory statement",
            "url": "https://example.invalid/source",
            "sha256": "a" * 64,
        }
        inventory = {
            "sealed blade": {
                "state": "carried",
                "location": "belt",
                "sources": [receipt],
                "counters": {
                    "charges": {
                        "current": 2,
                        "max": 2,
                        "protected": True,
                        "source": receipt,
                    }
                },
            }
        }
        report = card(inventory=inventory)
        self.assertTrue(report["ready"], report["errors"])
        self.assertEqual(report["card"]["inventory"], inventory)
        self.assertEqual(set(report["rules"]), {"base"})
        self.assertNotIn("charges", a.unit(report)["left"])
        round_trip = a.validate(s.compile_sheet(json.loads(json.dumps(report["card"]))))
        self.assertTrue(round_trip["ready"], round_trip["errors"])
        self.assertEqual(round_trip["card"]["inventory"], inventory)

        invalid = copy.deepcopy(inventory)
        invalid["sealed blade"]["counters"]["charges"]["current"] = 3
        self.assertFalse(card(inventory=invalid)["ready"])
        invalid = copy.deepcopy(inventory)
        invalid["sealed blade"]["activate"] = "main"
        self.assertFalse(card(inventory=invalid)["ready"])

    def test_arik_luck_blade_state_is_protected_but_good_fortune_is_live(self):
        report = cli.compile_files([EX / "arik.json"])
        blade = report["card"]["inventory"]["Luck Blade"]
        self.assertEqual((blade["state"], blade["location"]), ("carried", "belt"))
        self.assertEqual(
            blade["counters"]["wishes"],
            {
                "current": 2,
                "max": 2,
                "protected": True,
                "source": blade["counters"]["wishes"]["source"],
            },
        )
        self.assertEqual(report["card"]["pools"]["luck"]["reset"], "day")
        self.assertIn("Good Fortune", report["rules"])
        self.assertNotIn("wishes", a.unit(report)["left"])
        self.assertNotIn("Luck Blade", report["card"].get("forms", {}))
        self.assertEqual(
            report["card"]["inventory"]["Cloak of Wandering Thunder"]["state"], "worn"
        )
        anchors = {
            "Crown of Living Lightning",
            "Staff of the Unmarked Road",
            "Obsidian Signet Ring",
            "Compass of New Paths",
        }
        self.assertTrue(anchors <= set(report["card"]["inventory"]))
        self.assertTrue(
            all(report["card"]["inventory"][name]["location"] == "fitted case" for name in anchors)
        )
        self.assertEqual(
            {
                name: report["card"]["inventory"][name]["state"]
                for name in ("Original Pauldrons / Sabatons", "Stormheart", "Lambda substrate")
            },
            {
                "Original Pauldrons / Sabatons": "worn",
                "Stormheart": "integrated",
                "Lambda substrate": "integrated",
            },
        )
        self.assertNotIn("Stride articulated torso", report["card"]["inventory"])
        self.assertEqual(
            {
                name: (
                    report["card"]["inventory"][name]["state"],
                    report["card"]["inventory"][name]["location"],
                )
                for name in (
                    "Dimensional Anchor Pendant",
                    "Six soul-enhanced daggers",
                    "Medallion from Between Planes",
                    "Linked Bag",
                    "Boots of Temporal Displacement",
                    "Mask of Varn",
                )
            },
            {
                "Dimensional Anchor Pendant": ("worn", "throat"),
                "Six soul-enhanced daggers": ("stored", "heir reserve vault"),
                "Medallion from Between Planes": ("carried", "packed pouch"),
                "Linked Bag": ("carried", "on body (container unspecified)"),
                "Boots of Temporal Displacement": ("stored", "packed alternate kit"),
                "Mask of Varn": ("carried", "on person (slot unspecified)"),
            },
        )
        daggers = report["card"]["inventory"]["Six soul-enhanced daggers"]
        self.assertEqual(
            daggers["counters"]["quantity"],
            {
                "current": 6,
                "max": 6,
                "protected": False,
                "source": daggers["counters"]["quantity"]["source"],
            },
        )
        self.assertNotIn("quantity", a.unit(report)["left"])
        self.assertEqual(report["card"]["attributes"]["cha"], 20)
        for excluded in (
            "Last Door / blast core / Returning Sight",
            "Second Landing / Open Wing",
            "Nightwind / original Blast Scepter",
        ):
            self.assertNotIn(excluded, report["card"]["inventory"])
        self.assertEqual(
            report["card"]["displacement_protections"],
            [
                {
                    "item": "Dimensional Anchor Pendant",
                    "boundary": "planar",
                    "bypass": ["dark_prince_mass_teleport"],
                    "source": report["card"]["displacement_protections"][0]["source"],
                }
            ],
        )
        raw = json.loads((EX / "arik.json").read_text(encoding="utf8"))
        raw["inventory"]["Dimensional Anchor Pendant"]["state"] = "carried"
        self.assertFalse(a.validate(s.compile_sheet(raw))["ready"])
        hostile_voluntary = card(
            abilities={
                "Invalid consent": {
                    "time": "main",
                    "effects": [
                        {
                            "op": "relocate",
                            "target": "other",
                            "destination": [1, 2, 3],
                            "destination_plane": "astral",
                            "boundary": "planar",
                            "voluntary": True,
                        }
                    ],
                }
            }
        )
        self.assertFalse(hostile_voluntary["ready"])
        self.assertTrue(
            any(
                "only self relocation can be voluntary" in error
                for error in hostile_voluntary["errors"]
            )
        )

    def test_dated_inventory_overlay_does_not_change_default_or_grant_execution(self):
        default = cli.compile_files([EX / "arik.json"])
        operation = cli.compile_files(
            [EX / "arik.json"], overlay=EX / "arik-unohana-inventory.json"
        )
        self.assertTrue(default["ready"], default["errors"])
        self.assertTrue(operation["ready"], operation["errors"])
        self.assertEqual(
            (
                default["card"]["inventory"]["Six soul-enhanced daggers"]["state"],
                default["card"]["inventory"]["Six soul-enhanced daggers"]["location"],
            ),
            ("stored", "heir reserve vault"),
        )
        daggers = operation["card"]["inventory"]["Six soul-enhanced daggers"]
        self.assertEqual((daggers["state"], daggers["location"]), ("carried", "belt roll"))
        self.assertEqual(daggers["counters"]["quantity"]["current"], 6)
        self.assertEqual(
            daggers["sources"][0]["sha256"],
            "139af41438b7e3ae96906777f21ef8b4b3b4834a12ce2fdb2e2d6fffa142ef20",
        )
        self.assertNotIn("Six soul-enhanced daggers", operation["card"].get("forms", {}))
        self.assertNotIn("quantity", a.unit(operation)["left"])

    def test_mask_of_varn_worn_overlay_is_conditional_and_source_bound(self):
        default = cli.compile_files([EX / "arik.json"])
        worn = cli.compile_files(
            [EX / "arik.json"], overlay=EX / "arik-mask-of-varn-worn.json"
        )
        self.assertTrue(default["ready"], default["errors"])
        self.assertTrue(worn["ready"], worn["errors"])
        self.assertEqual(
            (
                default["card"]["inventory"]["Mask of Varn"]["state"],
                default["card"]["attributes"]["cha"],
            ),
            ("carried", 20),
        )
        self.assertEqual(
            (
                worn["card"]["inventory"]["Mask of Varn"]["state"],
                worn["card"]["attributes"]["cha"],
            ),
            ("worn", 22),
        )
        adjustment = worn["card"]["attribute_adjustments"][0]
        self.assertEqual(
            {
                key: adjustment[key]
                for key in ("item", "attribute", "base", "bonus", "effective", "keyed_delta")
            },
            {
                "item": "Mask of Varn",
                "attribute": "cha",
                "base": 20,
                "bonus": 2,
                "effective": 22,
                "keyed_delta": 1,
            },
        )
        self.assertEqual(
            adjustment["source"]["sha256"],
            "b980be2836389958bc3752d20926108937a0a0842bf988eb1582dd658cc01555",
        )
        self.assertEqual(default["card"]["saves"], worn["card"]["saves"])
        self.assertEqual(default["rules"], worn["rules"])

        base, _ = s.read(EX / "arik.json")
        overlay, _ = s.read(EX / "arik-mask-of-varn-worn.json")
        invalid = copy.deepcopy(overlay)
        invalid["inventory"]["Mask of Varn"]["state"] = "carried"
        self.assertFalse(a.validate(s.compile_sheet(base, invalid))["ready"])
        invalid = copy.deepcopy(overlay)
        invalid["attributes"]["cha"] = 20
        self.assertFalse(a.validate(s.compile_sheet(base, invalid))["ready"])

    def test_immortal_essence_is_a_sourced_base_survival(self):
        arik = cli.compile_files([EX / "arik.json"])
        self.assertTrue(arik["ready"], arik["errors"])
        self.assertEqual(arik["card"]["survival_pool"], "essence")
        self.assertEqual(
            arik["card"]["pools"]["essence"],
            {
                "max": 1,
                "reset": "day",
                "reset_source": {
                    "name": "Arik level-20 sheet: Immortal Essence first lethal blow once a day",
                    "sha256": "ff299a7abdf60d039496d40424b18071dbd38a3ba1f61acee690a52dd059f608",
                },
            },
        )
        self.assertEqual(
            arik["card"]["lethal_triggers"]["Death Throes"]["packets"],
            [
                {"kind": "fire", "value": "5d6"},
                {"kind": "negative", "value": "5d6"},
            ],
        )
        attacker = card(
            "Lethal source",
            abilities={
                "Lethal pulse": {
                    "time": "main",
                    "effects": [
                        {"op": "energy", "target": "other", "kind": "force", "value": 500}
                    ],
                }
            },
        )
        state = a.start([attacker, arik], 121)
        state["order"] = [0, 1]
        state, log = a.step(state, {"main": "Lethal pulse"})
        self.assertEqual(state["units"][1]["native"]["hp"], 1)
        self.assertEqual(state["units"][1]["left"]["essence"], 0)
        survival = next(event for event in log["events"] if event.get("survival") == "essence")
        self.assertEqual(
            survival["source"]["sha256"],
            "ff299a7abdf60d039496d40424b18071dbd38a3ba1f61acee690a52dd059f608",
        )
        state["order"] = [1, 0]
        with self.assertRaisesRegex(ValueError, "requires spatial scene binding"):
            a.step(state, {"main": "Lethal pulse"})


class Runtime(unittest.TestCase):
    def test_daily_reset_is_external_and_source_backed(self):
        source = {"name": "Test daily rule", "sha256": "a" * 64}
        x = card(
            pools={
                "daily": {
                    "max": 3,
                    "current": 1,
                    "reset": "day",
                    "reset_source": source,
                }
            }
        )
        self.assertTrue(x["ready"], x["errors"])
        state = setup(x)
        for _ in range(4):
            state, _ = a.step(state, {"main": "pass"})
        self.assertEqual(state["units"][0]["left"]["daily"], 1)
        self.assertFalse(
            card(pools={"daily": {"max": 1, "reset_source": source}})["ready"]
        )

    def test_atomic_rejection(self):
        state = setup(card())
        old = copy.deepcopy(state)
        with self.assertRaises(ValueError):
            a.step(state, {"main": "unknown"})
        self.assertEqual(old, state)

    def test_expiry_and_resource(self):
        x = card(features=["Patient Defense"], pools={"ki": {"max": 1}})
        state, event = a.step(setup(x), {"main": "pass"})
        self.assertEqual(state["units"][0]["left"]["ki"], 0)
        self.assertEqual(state["units"][0]["mods"][0]["value"], 4)
        state, _ = a.step(state, {"main": "pass"})
        state, _ = a.step(state, {"main": "pass"})
        self.assertFalse(state["units"][0]["mods"])

    def test_save_override(self):
        x = card(
            abilities={
                "test": dict(
                    time="main", effects=[dict(op="concede", target="other", save="will", dc=100)]
                )
            }
        )
        y = card(
            "B",
            features=["Legendary Resistance"],
            pools={"resistance": {"max": 1}},
            saves={"will": 0},
        )
        state, _ = a.step(setup(x, y))
        self.assertIsNone(state["winner"])
        self.assertEqual(state["units"][1]["left"]["resistance"], 0)

    def test_resume(self):
        state = setup(card())
        state, _ = a.step(state)
        self.assertEqual(a.step(state), a.step(json.loads(json.dumps(state))))

    def test_critical_skip(self):
        state = setup(card())
        state["units"][0]["native"]["incapacitated"] = True
        state, event = a.step(state)
        self.assertTrue(event["skipped"])
        self.assertFalse(state["units"][0]["native"]["incapacitated"])

    def test_preparation(self):
        x = card(
            abilities={"once": dict(time="main", prepared=True, effects=[dict(op="heal", value=1)])}
        )
        state, _ = a.step(setup(x))
        self.assertEqual(state["units"][0]["spent"], ["once"])
        state, _ = a.step(state, {"main": "pass"})
        with self.assertRaises(ValueError):
            a.step(state, {"main": "once"})

    def test_native_check(self):
        x = card(
            abilities={
                "test": dict(time="main", effects=[dict(op="native_check", skill=18, effects=[])])
            }
        )
        _, event = a.step(setup(x))
        self.assertEqual(event["events"][1]["system"], "GURPS")

    def test_score_stops_sequence(self):
        x = card(
            abilities={
                "test": dict(
                    time="main",
                    effects=[dict(op="profile", accuracy=100, dice="1d6", offsets=[0] * 10)],
                )
            }
        )
        state = setup(x, card("B", defense=0))
        state["goal"] = 1
        state, event = a.step(state)
        self.assertEqual(state["winner"], 0)
        self.assertEqual(state["score"], [1, 0])


class CrossEdition(unittest.TestCase):
    def test_approved_foreign_overlay(self):
        base = card()["sources"][0]
        for system in set(s.SYSTEMS) - {"35", "hybrid"}:
            raw = dict(name="A", system=system, hp=12, features=["gift"])
            patch = {k: v for k, v in base.items() if k != "system"}
            patch["library"] = {"gift": dict(time="start", effects=[dict(op="heal", value=1)])}
            r = a.validate(s.compile_sheet(raw, patch))
            self.assertTrue(r["ready"], r["errors"])
            self.assertIn("gift", r["rules"])
            self.assertEqual(r["card"]["hp"], 40)
            self.assertEqual(r["sources"][0]["hp"], 12)

    def test_class_math(self):
        r = s.compile_sheet(dict(system="35", classes=dict(monk=11, rogue=7, warlock=2)))
        self.assertEqual(r["card"]["bab"], 17)
        self.assertEqual(r["derived"]["base_saves"], dict(fort=10, ref=11, will=10))

    def test_compiled_edit_rejected(self):
        r = cli.compile_files([EX / "arik.json"])
        r["card"]["hp"] = 999
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "edit.json"
            cli.dump(r, path)
            with self.assertRaises(ValueError):
                cli.load(path)

    def test_native_hp_stays_separate(self):
        r = s.compile_sheet([dict(system="35", hp=200), dict(system="gurps4", hp=19)])
        self.assertEqual((r["card"]["hp"], r["card"]["native_hp"]), (200, 19))

    def test_conditional_save_and_resistance(self):
        effect = dict(op="energy", kind="lightning", target="other", value=10)
        x = card(abilities={"spell": dict(time="main", effects=[effect])})
        state, _ = a.step(setup(x, card("B", resistance={"lightning": "immune"})))
        self.assertEqual(state["units"][1]["native"]["hp"], 40)

    def test_missing_opponent_fields(self):
        effect = dict(op="concede", target="other", save="will", dc=14)
        x = card(abilities={"test": dict(time="main", effects=[effect])})
        with self.assertRaises(ValueError):
            cli.check_pair([x, card("B")], True)

    def test_cooldown(self):
        x = card(
            abilities={"once": dict(time="main", cooldown=1, effects=[dict(op="heal", value=1)])}
        )
        state, _ = a.step(setup(x))
        state, _ = a.step(state, {"main": "pass"})
        with self.assertRaises(ValueError):
            a.step(state, {"main": "once"})
        for _ in range(2):
            state, _ = a.step(state, {"main": "pass"})
        a.step(state, {"main": "once"})

    def test_recovery_uses_action(self):
        x = card(
            abilities={
                "ready": "Recover",
                "limited": dict(time="main", prepared=True, effects=[dict(op="heal", value=1)]),
                "ordinary": dict(time="main", effects=[dict(op="heal", value=1)]),
            }
        )
        state, _ = a.step(setup(x))
        state, _ = a.step(state, {"main": "pass"})
        with self.assertRaises(ValueError):
            a.step(state, {"main": "pass"})
        state, ev = a.step(state)
        self.assertEqual(state["units"][0]["spent"], [])
        self.assertIn("ordinary", [e.get("ability") for e in ev["events"]])


class Recipes(unittest.TestCase):
    def test_reusable_dc(self):
        base = EX / "foreign"
        r = cli.compile_files([base / "source.json"], base / "overlay.json", base / "layout.json")
        self.assertTrue(r["ready"], r["errors"])
        self.assertEqual(r["rules"]["Beacon"]["effects"][0]["dc"], 16)
        self.assertEqual(r["card"]["bab"], 4)
        self.assertEqual(r["suggestions"]["class_level_dc"], 16)
        other = copy.deepcopy(r["sources"])
        other[0]["class_level"] = 10
        updated = a.validate(s.compile_sheet(other, r["overlay"]))
        self.assertEqual(updated["rules"]["Beacon"]["effects"][0]["dc"], 18)

    def test_no_code(self):
        with self.assertRaises(ValueError):
            editions.apply_recipe({"$exec": "bad"}, [])
        with self.assertRaises(ValueError):
            editions.apply_recipe({"$calc": ["floor_divide", 2, 0]}, [])
        with self.assertRaises(ValueError):
            editions.apply_recipe({"$field": [-1, "name"]}, [{}])

    def test_mixed_text(self):
        x = s.text_fields(
            "Name: Vale\nSTR 12 DEX 14 CON 10 INT 13 WIS 12 CHA 8\nHP 31\nUnknown gift"
        )
        self.assertEqual(x["attributes"]["dex"], 14)
        self.assertIn("Unknown gift", x["unparsed"])

    def test_ability_cost_before_immunity(self):
        x = card(
            pools={"mana": {"max": 3}},
            abilities={
                "gift": dict(
                    time="main",
                    cost={"mana": 2},
                    effects=[
                        dict(op="energy", value="1d6", target="other", kind="cold", sr=True, cl=1)
                    ],
                )
            },
        )
        state, _ = a.step(setup(x, card("B", sr=100)))
        self.assertEqual(state["units"][0]["left"]["mana"], 1)
        self.assertEqual(state["units"][1]["native"]["hp"], 40)
