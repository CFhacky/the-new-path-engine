"""40K vehicles as fighters (owner ruling 2026-12-18: "Use the Space Marine as
pilot, front armour as DR") and the engine's extra hits (abilities
EXTRA_HITS: 40K Semi-Auto and Full Auto Bursts, Twin-linked, Storm).

Every tabletop vehicle name fights as the FFG vehicle profile crewed by the
Space Marine: Structural Integrity through the Wounds -> HP rule, the front
Armour as DR, the walker's own Strength and Agility, the vehicle's weapons
through the creature converter. Extra hits run on the Python reference and,
replayed from the same dice, on the Rust kernel, event for event. No book
text is needed (the vehicle numbers are committed with their receipts).
"""

import contextlib
import copy
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import abilities  # noqa: E402
import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

from scripts.importers import codex_wh40krp as c  # noqa: E402
from scripts.importers.codex_wh40krp_lib import idioms, tabletop, vehicles  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"


def dumps(x):
    return json.dumps(x, sort_keys=True)


def compiled(sheet):
    with tempfile.TemporaryDirectory() as folder:
        p = Path(folder) / "sheet.json"
        p.write_text(json.dumps(sheet), encoding="utf8")
        return characters.compile_files([p])


def wearer(points, dr):
    sheet = json.loads((CONTROLS / "evoker.json").read_text(encoding="utf8"))
    sheet.update(armour={"points": points}, dr=dr)
    return compiled(sheet)


def striker(**terms):
    sheet = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
    sheet["abilities"]["Test Gun"] = dict(time="main", effects=[dict(
        op="profile", accuracy=14, dice="2d10", bonus=4, multiplier=1, **terms)])
    return compiled(sheet)


def expected_extra(spec, margin):
    n = min(spec["max"], margin // spec["per"]) if spec["per"] else 0
    n += int(spec["twin"] and margin >= abilities.TWIN_LINKED_MARGIN)
    return 2 * (n + 1) - 1 if spec["storm"] else n


class Validation(unittest.TestCase):
    def test_extra_hits_shapes(self):
        base = dict(op="profile", accuracy=1, dice="2d10")
        good = dict(per=2, max=10, twin=False, storm=False)
        for spec in (good, dict(good, twin=True), dict(per=0, max=0, twin=True, storm=False),
                     dict(per=0, max=0, twin=False, storm=True), dict(per=4, max=2, twin=True, storm=True)):
            abilities.validate_effect(dict(base, extra_hits=spec), {})
        for bad in (dict(good, per=-1), dict(good, max=21), dict(good, per=2, max=0),
                    dict(per=0, max=0, twin=False, storm=False), dict(good, twin=1),
                    {k: v for k, v in good.items() if k != "storm"}, dict(good, extra=1), 3):
            with self.assertRaises(ValueError, msg=bad):
                abilities.validate_effect(dict(base, extra_hits=bad), {})
        for other in (dict(damage_kind="fire"), dict(best_pair=True), dict(touch=True)):
            with self.assertRaises(ValueError, msg=other):
                abilities.validate_effect(dict(base, extra_hits=good, **other), {})


@unittest.skipUnless(NATIVE, "Rust unavailable")
class ExtraHits(unittest.TestCase):
    """The same fights on the Python reference and the kernel, event for event."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def fight(self, reports, seed, rounds=3):
        state = r.start(
            reports,
            [dict(id="Wearer", team="a", position=[0, 0, 0], speed=30, living=True,
                  dodge_override=dict(value=0, label="fixture: no Dodge")),
             dict(id="Striker", team="b", position=[5, 0, 0], speed=30)],
            seed, scoped=True,
        )
        state["order"] = [1, 0]
        for u in state["units"]:
            u["native"]["hp"] = 400
        played = []
        plans = [{"main": "Test Gun"}, {}]
        for turn in range(2 * rounds):
            plan = plans[turn % 2]
            _, live = r.step(copy.deepcopy(state), plan)
            state["tape"], state["cursor"] = [list(x) for x in live["dice"]], 0
            a, la = r.step(copy.deepcopy(state), plan)
            with bridge.native(self.exe, "replay"):
                b, lb = bridge.turn(copy.deepcopy(state), plan)
            self.assertEqual(dumps(la), dumps(lb))
            self.assertEqual(dumps(a), dumps(b))
            played.append(la)
            state = a
            state.pop("tape", None)
            state.pop("cursor", None)
        return played

    def test_extra_hits_match_and_follow_the_margin(self):
        specs = (dict(per=2, max=10, twin=False, storm=False),
                 dict(per=4, max=2, twin=True, storm=False),
                 dict(per=0, max=0, twin=False, storm=True),
                 dict(per=2, max=3, twin=True, storm=True))
        seen = 0
        for spec in specs:
            for terms in (dict(), dict(drop_lowest=2, pen=2)):
                for seed in range(5):
                    with self.subTest(spec=spec, terms=terms, seed=seed):
                        logs = self.fight([wearer(4, 6), striker(extra_hits=spec, **terms)], seed)
                        # The striker's own turns (the wearer strikes back on the others).
                        for e in (e for log in logs[::2] for e in log["events"] if "attacker" in e):
                            if e.get("result") != "HIT — damage dealt":
                                self.assertNotIn("extra_hits", e)
                                continue
                            margin = max(0, e["d20_total"] - e["target_ac"])
                            hits = e.get("extra_hits", [])
                            self.assertEqual(len(hits), expected_extra(spec, margin))
                            for h in hits:
                                seen += 1
                                self.assertEqual(h["damage"], max(0, h["raw"] - h["dr"]))
                                self.assertEqual(len(h["dmg_rolls"]), 2)
                                self.assertEqual(len(h.get("dropped_dice", [])), terms.get("drop_lowest", 0))
                                # Pen 2 takes 2 off the 4 Armour Points.
                                self.assertLessEqual(h["dr"], 6 + 4 - terms.get("pen", 0))
        self.assertGreater(seen, 20)


class Cards(unittest.TestCase):
    def test_every_vehicle_is_committed_with_receipts(self):
        profiles = c.vehicle_profiles()
        self.assertEqual(set(profiles), set(vehicles.VEHICLES))
        for key, entry in profiles.items():
            spec = vehicles.VEHICLES[key]
            self.assertEqual(set(entry), {"name", "book", "pages", "sha256", "stats", "calls", "repair"})
            self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$")
            self.assertEqual(entry["repair"]["sha256"], entry["sha256"])
            for page in spec["pages"]:
                self.assertIn(f"page {page}", entry["repair"]["source"])
            self.assertEqual(entry["stats"]["si"], spec["si"])

    @unittest.skipUnless(c._source_repair.load(c.VEHICLE_PAGES), "private vehicle page text not present")
    def test_committed_vehicles_match_the_private_text(self):
        self.assertEqual(json.loads(json.dumps(c.build_vehicles())), c.vehicle_profiles())

    def test_cards_follow_the_ruling(self):
        for key, entry in c.vehicle_profiles().items():
            v = entry["stats"]
            # The Space Marine, or the Dark Eldar crew (owner rulings 2026-12-18).
            pilot = c._pilot(entry["name"])["stats"]["characteristics"]
            with self.subTest(vehicle=entry["name"]):
                card, actor = c.vehicle_card(entry)
                # Structural Integrity through the Wounds -> HP rule; front
                # Armour as the DR and as the points Pen acts on.
                # Structural Integrity x 5, then 10 levels of the Vehicle
                # Critical Hit Chart (Rites of Battle p. 169-170).
                self.assertEqual(card["hp"], idioms.hp(v["si"]) + 10 * idioms.DAMAGE_SCALE)
                self.assertEqual(card["critical_damage"],
                                 {"levels": 10, "hp_per_level": idioms.DAMAGE_SCALE, "table": "vehicle"})
                self.assertEqual(card["dr"], v["armour"]["front"])
                self.assertEqual(card["armour"], {"points": v["armour"]["front"]})
                ch = card["characteristics"]
                for k in ("ws", "bs", "t", "int", "per", "wp", "fel"):
                    self.assertEqual(ch[k], pilot[k], k)
                if v.get("walker"):
                    self.assertEqual((ch["s"], ch["ag"]), (v["walker"]["s"], v["walker"]["ag"]))
                elif not v.get("rider"):
                    # A tank does not melee: no Strength, no unarmed attack, only
                    # the melee weapons the profile prints (the Reaver's
                    # bladevanes).
                    self.assertNotIn("s", ch)
                    printed = sum(w["melee"] for w in v["weapons"])
                    # A Flame weapon is a test, not an attack roll: ranged.
                    self.assertEqual(sum(r["effects"][0]["op"] == "profile" and not r["effects"][0].get("ranged")
                                         for r in card["abilities"].values()), printed)
                size = 0 if v.get("flickerfield") else vehicles.SIZE_TO_HIT[v["size"]] // 5
                self.assertEqual(card["ac"], 10 + (card["attributes"]["dex"] - 10) // 2 - size
                                 if "dex" in card["attributes"] else 10 - size)
                self.assertEqual(actor["speed"], 0 if v["speed"] == 0 else idioms.speed(v["speed"]))
                report, _ = c.vehicle_report(key, reviewed=True)
                self.assertTrue(report["ready"], report["errors"])

    def test_weapon_qualities_reach_the_card(self):
        card, _ = c.vehicle_card(c.vehicle_profiles()["land raider"])
        lascannon = card["abilities"]["Sponson-mounted twin-linked lascannons"]["effects"][0]
        self.assertEqual(lascannon["extra_hits"], dict(per=0, max=0, twin=True, storm=False))
        self.assertEqual(lascannon["accuracy"], idioms.attack(45 + 20))
        self.assertEqual((lascannon["dice"], lascannon["bonus"], lascannon["pen"]), ("12d10", 20, 10))
        bolters = card["abilities"]["Turret-mounted twin-linked heavy bolters"]
        self.assertTrue(bolters["full_round"])
        self.assertEqual(bolters["effects"][0]["extra_hits"], dict(per=2, max=10, twin=True, storm=False))
        self.assertEqual(bolters["effects"][0]["accuracy"], idioms.attack(45 + 20 + 20))
        self.assertEqual(bolters["effects"][0]["drop_lowest"], 2)
        rhino, _ = c.vehicle_card(c.vehicle_profiles()["rhino"])
        storm = rhino["abilities"]["Pintle-mounted storm bolter"]
        # S/2/4: the Full Auto Burst, one hit a Degree up to 4, Storm doubling.
        self.assertEqual(storm["effects"][0]["extra_hits"], dict(per=2, max=4, twin=False, storm=True))
        self.assertTrue(storm["full_round"])
        # The Ironclad parries with its Close Combat Weapon, not the Unwieldy
        # seismic hammer it strikes with first.
        ironclad, _ = c.vehicle_card(c.vehicle_profiles()["ironclad dreadnought"])
        # The two-weapon pair leads; of the single weapons the seismic hammer.
        self.assertEqual(list(ironclad["abilities"])[:2],
                         ["Seismic hammer and Dreadnought Close Combat Weapon", "Seismic hammer"])
        # Power Field (abilities POWER_FIELD): the weapon carries the flag,
        # and the card parries with a power weapon.
        self.assertTrue(ironclad["abilities"]["Dreadnought Close Combat Weapon"]["effects"][0]["power_field"])
        self.assertTrue(ironclad["power_field_parry"])
        self.assertFalse(any("power field" in o for o in ironclad["omitted"]))
        self.assertNotIn("Seismic hammer: unwieldy not applied", ironclad["omitted"])
        # Two-Weapon Wielder with Ambidextrous (Rites of Battle PDF page 182):
        # two melee or two ranged weapons in one Full Action at -10 (-2) each.
        pair = ironclad["abilities"]["Seismic hammer and Dreadnought Close Combat Weapon"]
        self.assertTrue(pair["full_round"])
        self.assertEqual([e["accuracy"] for e in pair["effects"]],
                         [ironclad["abilities"][k]["effects"][0]["accuracy"] - 2
                          for k in ("Seismic hammer", "Dreadnought Close Combat Weapon")])
        self.assertIn("Astartes Meltagun and Astartes Storm Bolter", ironclad["abilities"])
        self.assertFalse(any("Combat Walker" in k and " and " in k for k in ironclad["abilities"]))
        # Frag Assault Launchers (PDF page 182): a Free Action, no roll, one
        # shot a fight.
        frag = ironclad["abilities"]["Frag Assault Launchers"]
        self.assertEqual((frag["time"], frag["cost"], frag["effects"][0]["op"]),
                         ("swift", {"frag_assault_launchers": 1}, "energy"))
        self.assertEqual(ironclad["pools"]["frag_assault_launchers"], {"max": 1, "reset": "encounter"})
        pin = frag["effects"][1]
        self.assertEqual((pin["op"], pin["stat"], pin["modifier"], pin["fail"][0]["stat"]),
                         ("test", "wp", 0, "pinned"))
        # Power of the Machine Spirit (PDF page 172): one more weapon at BS 50.
        crusader, _ = c.vehicle_card(c.vehicle_profiles()["land raider crusader"])
        spirit = next(r for k, r in crusader["abilities"].items() if k.endswith("(Machine Spirit)"))
        self.assertEqual(spirit["effects"][1]["accuracy"],
                         idioms.attack(50 + c.weapon_terms(next(
                             w for w in c.vehicle_block(c.vehicle_profiles()["land raider crusader"])["stats"]["weapons"]
                             if w["name"] == "Sponson-mounted Hurricane Bolters"))[1]))
        self.assertEqual(next(iter(crusader["abilities"])), next(k for k in crusader["abilities"]
                                                                if k.endswith("(Machine Spirit)")))
        furioso, _ = c.vehicle_card(c.vehicle_profiles()["furioso dreadnought"])
        self.assertEqual(furioso["abilities"]["Bloodfists"]["effects"][0]["offsets"], [-2, -2])

    def test_every_tabletop_vehicle_name_resolves_to_its_fighter(self):
        aliases = c.tabletop_aliases()
        names = c.vehicle_names()
        for unit, (key, _why) in vehicles.UNITS.items():
            for form in tabletop.forms(unit):
                with self.subTest(form=form):
                    self.assertEqual(names[aliases[form]], key)
                    self.assertIsNone(c.tabletop_gap(form))
        self.assertEqual(aliases["space-marine-biker-wh40k"], "space-marine-bike-40k")
        self.assertEqual(aliases["harl-jetbike-ld"], "reaver-jetbike-40k")
        self.assertEqual(aliases["predator"], "predator-tank-40k")
        report, _actor, notes = c.fight_sheet("venom")
        self.assertTrue(report["ready"], report["errors"])
        self.assertEqual(notes[0], vehicles.CREW_LINE.format(
            book="Rogue Trader: The Soul Reaver", crew="Kabalite Warrior"))
        self.assertTrue(any("pilot and the passenger are both the Kabalite Warrior" in n
                            for n in notes))
        self.assertFalse(any("Space Marine" in n for n in notes if "Pilot" in n or "Crew" in n))
        card, _ = c.vehicle_card(c.vehicle_profiles()["venom"])
        self.assertIn("Kabalite Warrior", card["source"])
        card, _ = c.vehicle_card(c.vehicle_profiles()["reaver jetbike"])
        self.assertIn("p.124 Reaver", card["source"])
        self.assertTrue(any("fights as venom-40k: the FFG roleplay vehicle profile Venom" in n for n in notes))


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Fights(unittest.TestCase):
    def test_vehicle_names_fight_on_the_kernel(self):
        import fight
        kernel()
        for name, winners in (("Dreadnought", "Adeptus Astartes Dreadnought"),
                              ("Land Raider", "Land Raider"),
                              ("Space Marine Biker", "Space Marine Bike")):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                fight.main([name, "hobgoblin", "--seed", "1"])
            text = out.getvalue()
            with self.subTest(name=name):
                self.assertIn("on the Rust kernel", text)
                self.assertRegex(text, r"\nWinner: (Hobgoblin Warrior|" + winners + r")\n")
                self.assertIn("40K " + winners + ": Pilot: the Space Marine", text)
                self.assertNotIn("D35E 40K", text)


if __name__ == "__main__":
    unittest.main()
