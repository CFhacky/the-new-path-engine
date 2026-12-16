"""WFRP 2e creatures and Warhammer wargame profiles as fight cards
(scripts/importers/codex_warhammer_other.py).

Runs from the committed table. With the private Codex export present, the
table is also rebuilt from it and compared. With NATIVE_REQUIRED=1 (or cargo
on PATH) every converted card's attacks run on the Python reference and the
Rust kernel from the same dice tape."""

import copy
import json
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT)]

import abilities  # noqa: E402
import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402
from scripts.importers import codex_warhammer_other as cx  # noqa: E402
from scripts.importers.codex_warhammer_other_lib import statblock as sb  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
# Rows converted when this table was built (2026-12-08 export).
# A 40K tabletop profile is not a conversion source (system-translator
# source-protocols.md): those rows are refused, never carded.
FLOOR = {"wfrp_creature": 230, "whfb_wargame": 240}


def dumps(x):
    return json.dumps(x, sort_keys=True)


def converted():
    return [k for k in sorted(cx.table_cache()) if cx.valid(k)]


class Table(unittest.TestCase):
    def test_counts_meet_the_floor(self):
        counts, gaps, _ = cx.summary()
        for family, floor in FLOOR.items():
            self.assertGreaterEqual(counts[family]["converted"], floor, family)
        self.assertTrue(all(isinstance(k, str) and k for k in gaps))

    def test_table_holds_rules_and_receipts_only(self):
        allowed = {"sha256", "profile_sha256", "rule", "actor", "params", "omitted", "gap",
                   "fighter", "stale_translation"}
        for key, entry in cx.table_cache().items():
            self.assertLessEqual(set(entry), allowed, key)
            self.assertNotIn("full", entry)
            for h in ("sha256", "profile_sha256"):
                if entry.get(h) is not None:
                    self.assertRegex(entry[h], r"^[0-9a-f]{64}$")
        directives = {"sha256", "attacks", "impact", "poison", "ap", "resistance",
                      "melee_kind", "melee_touch", "gaps"}
        for key, entry in cx.prose().items():
            self.assertLessEqual(set(entry), directives, key)
            self.assertIn(key, cx.table_cache())

    def test_every_converted_card_compiles_and_validates(self):
        for key in converted():
            card = cx.table_cache()[key]["rule"]
            with self.subTest(key=key):
                report = cx.compile_card(card, reviewed=True)
                self.assertTrue(report["ready"], report["errors"])
                for rule in card["abilities"].values():
                    for e in rule["effects"]:
                        abilities.validate_effect(e, set())
                self.assertIn("translator", card["notes"][0])

    def test_contract(self):
        key = converted()[0]
        family, book, name = key.split("|")
        edition = cx.FAMILIES[family][0]
        self.assertTrue(cx.codex_converted(edition, family, book, name))
        self.assertIsNone(cx.codex_gap(edition, family, book, name))
        self.assertFalse(cx.codex_converted("35", family, book, name))
        self.assertIsNone(cx.codex_gap("35", family, book, name))
        failing = [k for k in sorted(cx.table_cache()) if "#" not in k and not cx.valid(k)]
        family, book, name = failing[0].split("|")
        self.assertFalse(cx.codex_converted(cx.FAMILIES[family][0], family, book, name))
        self.assertTrue(cx.codex_gap(cx.FAMILIES[family][0], family, book, name))
        self.assertIn("row not in the committed table",
                      cx.codex_gap("wfrp", "wfrp_creature", "No Book", "No Such Creature"))

    def test_fighter_names(self):
        names = cx.creature_names()
        self.assertEqual(len(names), len(converted()))
        suffixes = Counter(n.rsplit("-", 1)[1] for n in names)
        self.assertEqual(set(suffixes), {"wfrp", "whfb"})
        report, actor, notes = cx.fight_sheet(sorted(names)[0])
        self.assertTrue(report["ready"])
        self.assertIn("speed", actor)
        self.assertIn("translator", notes[0])

    def test_fight_runs(self):
        import fight
        wfrp = sorted(n for n in cx.creature_names() if n.endswith("-wfrp"))[0]
        whfb = sorted(n for n in cx.creature_names() if n.endswith("-whfb"))[0]
        trace, final, skipped, engine = fight.run([wfrp], [whfb], 0, python=True)
        self.assertTrue(trace["attempts"])


class Fixture(unittest.TestCase):
    def test_characteristic_mapping_follows_the_translator_table(self):
        self.assertEqual([sb.score(c) for c in (25, 30, 40, 50, 60, 70, 80)],
                         [9, 10, 12, 14, 16, 18, 22])
        # WS to attack total: a State Trooper (about 31) +3 to +6, a Chaos
        # Warrior (about 45) +9 to +12, by the file's own anchors.
        self.assertTrue(3 <= sb.attack(31) <= 6 and 9 <= sb.attack(45) <= 12)
        self.assertEqual(sb.ap_to_ac(5), 8)
        self.assertEqual(sb.speed_ft(4), 30)
        self.assertEqual([sb.dice_for(m) for m in (-3, -1, 0, 1, 2)],
                         ["1d4", "1d6", "1d8", "1d10", "1d12"])
        self.assertEqual(sb.dice_for(0, impact=True), "1d12")
        self.assertEqual(sb.test_dc(-10), 17)

    def test_profile_parser(self):
        p = sb.parse_profile("M 4 WS 3 BS 3 S 3 T 3 W 1 I 3 A 1 Ld 7")
        self.assertEqual(p["WS"], "3")
        p = sb.parse_profile("WS 4 BS 4 S 4 T 4(5) W 1 I 4 A 2 Ld 9 Sv 3+")
        self.assertEqual((p["T"], p["Sv"]), ("4(5)", "3+"))
        p = sb.parse_profile("c1 4 c2 4 c3 4 c4 3 c5 4 c6 1 c7 3 c8 1 c9 1 c10 0")
        self.assertEqual((p["M"], p["Ld"]), ("4", "10"))
        with self.assertRaises(sb.Unsupported):
            sb.parse_profile("c1 4 c2 4 c3 1")

    def test_tabletop_card(self):
        row = dict(f=dict(profile="M 4 WS 5 BS 3 S 4 T 4 W 1 I 5 A 2 Ld 8 Sv 3+"), full=None)
        with self.assertRaises(sb.Unsupported):
            sb.tabletop_card(row, "wh40k")  # tabletop 40K is not a source
        # The Chaos Warrior anchor of wargame-profile-conversion.md: Tier 4,
        # attack +9 to +12 from 7-9 HD, STR 16-18, CON 14-16, DEX 14-16,
        # WIS 13-15 with a good Will save, natural armour +2 to +4.
        card, gaps, actor = sb.tabletop_card(row, "whfb")
        first = next(iter(card["abilities"].values()))["effects"][0]
        self.assertEqual(first["offsets"], [0, 0])
        self.assertTrue(9 <= first["accuracy"] <= 12 and 7 <= card["hd"] <= 9)
        a = card["attributes"]
        self.assertTrue(16 <= a["str"] <= 18 and 14 <= a["con"] <= 16 and 14 <= a["dex"] <= 16)
        self.assertTrue(13 <= a["wis"] <= 15)
        self.assertEqual(card["notes"][0][:6], "tier 4")
        self.assertEqual(card["ac"], 10 + (a["dex"] - 10) // 2 + 2 + 8)
        self.assertEqual(actor["speed"], 30)
        with self.assertRaises(sb.Unsupported):
            sb.tabletop_card(dict(f=dict(profile="BS 4 Front 14 Side 14 Rear 14")), "whfb")
        ward = dict(f=dict(profile="M 6 WS 6 BS 5 S 5 T 4 W 2 I 6 A 3 Ld 9"),
                    full="SPECIAL RULES: Magic Resistance (1). Ward save 4+.")
        card, gaps, _ = sb.tabletop_card(ward, "whfb")
        self.assertEqual((card["dr"], card["sr"]), (10, 10 + card["hd"]))
        self.assertTrue(120 <= card["hp"] <= 180)  # Tier 3
        frenzy = dict(f=dict(profile="M 4 WS 3 BS 3 S 3 T 3 W 1 I 3 A 1 Ld 7"),
                      full="SPECIAL RULES: Frenzy, Flaming Attacks.")
        card, gaps, _ = sb.tabletop_card(frenzy, "whfb")
        first = next(iter(card["abilities"].values()))["effects"][0]
        self.assertEqual((first["offsets"], first["damage_kind"]), ([0, 0], "fire"))

    def test_weapon_splitting(self):
        parts = sb.split_weapons("Hand Weapon (Sword) (1d10+4; CV +1), Dagger or Bow; "
                                 "Claws and Great Weapon, Best Crafted Shield")
        self.assertEqual([p[0] for p in parts],
                         ["Hand Weapon", "Dagger", "Claws", "Great Weapon", "Shield"])
        self.assertEqual(parts[1][2], ["Bow"])

    def test_wfrp_card_from_structured_fields(self):
        index = cx._other_editions().wfrp2e()
        row = dict(f=dict(ws="41", bs="30", s="45", t="40", ag="35", wp="30", a="2", w="14",
                          sb="4", m="4", weapons="Great Weapon, Bow",
                          talents="Strike Mighty Blow"), full="")
        card, gaps, actor = sb.wfrp_card(row, index)
        great = card["abilities"]["Great Weapon"]["effects"][0]
        self.assertEqual((great["dice"], great["power_category"]), ("1d12", "two_hand"))
        self.assertEqual(great["bonus"], 1 + 1)  # Str mod 1 (no half on +1), Mighty Blow
        bow = card["abilities"]["Bow"]["effects"][0]
        self.assertEqual((bow["dice"], bow["max_range"], bow["ranged"]), ("1d8", 144, True))
        self.assertEqual(card["hp"], 49)  # the table's own example: W 14 is 45-55 HP


@unittest.skipUnless(cx.EXPORT.exists(), "private Codex export not present")
class AgainstTheExport(unittest.TestCase):
    """Rows whose text and profile still match their receipts rebuild to the
    committed card."""

    def test_unchanged_rows_rebuild_identically(self):
        index = cx._other_editions().wfrp2e()
        table = cx.table_cache()
        checked = 0
        for key, row in cx.keyed(cx.export_rows(cx.EXPORT)):
            entry = table.get(key)
            self.assertIsNotNone(entry, key)
            fresh = cx.convert(row, index)
            if (fresh["sha256"], fresh["profile_sha256"]) != (entry["sha256"],
                                                               entry["profile_sha256"]):
                continue
            self.assertEqual(dumps(fresh.get("rule")), dumps(entry.get("rule")), key)
            checked += 1
        self.assertGreater(checked, 500)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Every converted card's single attack and full attack, and every stated
    extra (touch, fire, poison rider, ranged, impact), against the control
    hobgoblin: identical on the Python reference and the kernel."""

    def test_converted_cards_match_on_the_kernel(self):
        exe = kernel()
        hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
        # As fight.no_dodge: AC alone against a ranged attack that hits.
        hob["card"]["dodge"] = 0
        turns, kinds = 0, Counter()
        with bridge.native(exe, "replay"):
            for key in converted():
                card = cx.table_cache()[key]["rule"]
                report = cx.compile_card(card, reviewed=True)
                # The attacks: the routine and the single attack (Fear, Terror
                # and Ethereal are swift).
                labels = [k for k in card.get("policy", card["abilities"])
                          if card["abilities"][k].get("time") == "main"][:2]
                for label in labels:
                    e = card["abilities"][label]["effects"][0]
                    with self.subTest(key=key, attack=label):
                        state = r.start(
                            [report, copy.deepcopy(hob)],
                            [dict(id="Beast", team="a", position=[0, 0, 0], speed=30),
                             dict(id="Hob", team="b", position=[5, 0, 0], speed=30,
                                  standard=["Longsword"])],
                            0, scoped=True,
                        )
                        state["order"] = [0, 1]
                        state["units"][1]["native"]["hp"] = 200
                        plan = {"main": label}
                        _, live = r.step(copy.deepcopy(state), plan)
                        state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
                        a, la = r.step(copy.deepcopy(state), plan)
                        b, lb = bridge.turn(copy.deepcopy(state), plan)
                        self.assertEqual(dumps(la), dumps(lb))
                        self.assertEqual(dumps(a), dumps(b))
                        turns += 1
                        kinds["full attack" if e.get("offsets", [0]) != [0] else "attack"] += 1
                        for k in ("touch", "damage_kind", "on_hit", "ranged"):
                            if e.get(k):
                                kinds[k] += 1
        self.assertGreaterEqual(turns, 40)
        for k in ("attack", "full attack", "touch", "damage_kind", "on_hit", "ranged"):
            self.assertGreater(kinds[k], 0, k)


if __name__ == "__main__":
    unittest.main()
