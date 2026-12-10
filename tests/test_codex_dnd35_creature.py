"""3.5 Codex creatures (families creature and epic_monster) as fight cards.

The committed table (scripts/importers/data/codex_dnd35_creature/) holds only
engine rules and a sha256 of each row's private full text. These tests run
from that table alone; when the private export is present (CODEX_EXPORT, or
the default private/codex-build path) its rows are also re-parsed and checked
against the committed cards and hashes.
"""

import copy
import json
import os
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
from importers import codex_dnd35_creature as cx  # noqa: E402
from importers.codex_dnd35_creature_lib import statblock  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
EXPORT = Path(os.environ.get("CODEX_EXPORT")
              or ROOT.parent / "private" / "codex-build" / "engine_data.json")


def dumps(x):
    return json.dumps(x, sort_keys=True)


def kinds(card):
    """The effect kinds a card exercises, for spreading the parity sample."""
    out = set()
    for rule in card["abilities"].values():
        for e in rule["effects"]:
            out.add(e["op"] + (" full" if rule.get("full_round") else ""))
            for k in ("damage_kind", "riders", "touch", "nonlethal_packets", "cone", "ranged"):
                if k in e:
                    out.add(k)
            if e.get("critical", 20) < 20:
                out.add("threat range")
            if e.get("multiplier", 2) > 2:
                out.add("multiplier")
            if len(e.get("offsets", [0])) > 1:
                out.add("several swings")
    if card.get("resistance"):
        out.add("resistance")
    if card.get("sr"):
        out.add("sr")
    return out


def parity_sample(n_per_kind=12):
    """Row keys spread across effect kinds: up to n_per_kind rows per kind."""
    seen, picked = Counter(), []
    for key in sorted(cx.table()):
        ks = kinds(cx.table()[key]["rule"])
        if any(seen[k] < n_per_kind for k in ks):
            picked.append(key)
            seen.update(ks)
    return picked, seen


class Table(unittest.TestCase):
    def test_every_committed_rule_validates_and_compiles(self):
        self.assertGreater(len(cx.table()), 550)
        for key, entry in cx.table().items():
            with self.subTest(row=key):
                self.assertIn(set(entry), ({"sha256", "rule", "actor", "params"},
                                           {"sha256", "rule", "actor", "params", "repair"}))
                self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$")
                if "repair" in entry:
                    # A clean scan's receipt: its hash and file/line, never its text.
                    self.assertEqual(set(entry["repair"]), {"sha256", "source"})
                    self.assertRegex(entry["repair"]["sha256"], r"^[0-9a-f]{64}$")
                    self.assertRegex(entry["repair"]["source"], r" line \d+$")
                family, book, name = cx.base_key(key).split("|", 2)
                self.assertIn(family, cx.FAMILIES)
                pools = set(entry["rule"].get("pools", {}))
                self.assertTrue(entry["rule"]["abilities"])
                for rule in entry["rule"]["abilities"].values():
                    for e in rule["effects"]:
                        abilities.validate_effect(e, pools)
                # A row converts as a Codex identity only when every row
                # sharing its family, book and name converts.
                whole = cx.base_key(key) not in cx._partial()
                self.assertEqual(cx.codex_converted("35", family, book, name), whole)
                self.assertEqual(cx.codex_gap("35", family, book, name) is None, whole)

    def test_cards_compile_as_sheets(self):
        for key in sorted(cx.table())[::7]:
            with self.subTest(row=key):
                report = cx.creature_report(key)
                self.assertTrue(report["ready"], report["errors"])

    def test_no_private_text_is_committed(self):
        """Only rules, short feature labels and hashes: no string long enough
        to be rules prose."""
        def strings(x):
            if isinstance(x, dict):
                for k, v in x.items():
                    yield k
                    yield from strings(v)
            elif isinstance(x, list):
                for v in x:
                    yield from strings(v)
            elif isinstance(x, str):
                yield x

        for path in (cx.RULES, cx.GAPS):
            data = json.loads(path.read_text(encoding="utf8"))
            longest = max(strings(data), key=len)
            self.assertLess(len(longest), 200, (path.name, longest[:80]))

    def test_rows_d35e_converts_stay_with_d35e(self):
        import d35e_import

        self.assertTrue(d35e_import.codex_converted("creature", "MM1", "Owlbear"))
        self.assertFalse(cx.codex_converted("35", "creature", "MM1", "Owlbear"))
        self.assertNotIn("creature|MM1|Owlbear", cx.table())
        for key in cx.table():
            self.assertFalse(d35e_import.codex_converted(*cx.base_key(key).split("|", 2)), key)

    def test_other_editions_and_families_are_not_claimed(self):
        key = next(iter(cx.table()))
        family, book, name = cx.base_key(key).split("|", 2)
        self.assertFalse(cx.codex_converted("5e", family, book, name))
        self.assertFalse(cx.codex_converted("35", "spell", book, name))

    def test_gaps_name_a_reason(self):
        self.assertGreater(len(cx.gaps()), 100)
        self.assertFalse(set(cx.gaps()) & set(cx.table()))
        for key, tag in cx.gaps().items():
            self.assertTrue(tag and isinstance(tag, str), key)

    def test_fighter_names(self):
        names = cx.creature_names()
        self.assertEqual(len(names), len(cx.table()))
        self.assertTrue(all(n.endswith("-cx") for n in names))
        report, actor, notes = cx.fight_sheet("storm-drake-cx")
        self.assertEqual(report["card"]["name"], "Storm Drake")
        self.assertEqual(actor, {"speed": 60, "reach": 15})
        self.assertIsNone(cx.fight_sheet("owlbear"))

    def test_fight_runs_a_codex_creature(self):
        import fight

        trace, final, skipped, engine = fight.run(["hobgoblin"], ["storm-drake-cx"], 3, True)
        self.assertIn(fight.winner(trace, final), ("Storm Drake", "Hobgoblin Warrior", "a", "b"))


class Parser(unittest.TestCase):
    """Synthetic stat blocks (no Codex text) in the two printed layouts."""

    OLD = "\n".join([
        "Test Beast",
        "Large Magical Beast",
        "Hit Dice: 6d10+18 (51 hp)",
        "Initiative: +2",
        "Speed: 40 ft. (8 squares), fly 60 ft. (poor)",
        "Armor Class: 17 (-1 size, +2 Dex, +6 natural), touch 11, flat-footed 15",
        "Base Attack/Grapple: +6/+15",
        "Attack: Bite +10 melee (2d6+5/19-20 plus 1d6 fire)",
        "Full Attack: Bite +10 melee (2d6+5/19-20 plus 1d6 fire) and 2 claws +5 melee",
        "(1d6+2)",
        "Space/Reach: 10 ft./10 ft.",
        "Special Attacks: Breath weapon, improved grab",
        "Special Qualities: Darkvision 60 ft., resistance to cold 10, spell resistance 15",
        "Saves: Fort +8, Ref +7, Will +3",
        "Abilities: Str 20, Dex 14, Con 16, Int 4, Wis 12, Cha 8",
        "Skills: Listen +6",
        "Breath Weapon (Su): 30-foot cone, once every 1d4 rounds, damage 6d6 fire,",
        "Reflex DC 16 half.",
        "Improved Grab (Ex): Text.",
    ])
    NEW = "\n".join([
        "Test Fiend",
        "CE Medium outsider (chaotic, evil, extraplanar)",
        "Init +7; Senses darkvision 60 ft.; Listen +9, Spot +9",
        "AC 22, touch 13, flat-footed 19",
        "(+3 Dex, +9 natural)",
        "hp 85 (10 HD); DR 10/good",
        "Immune electricity, poison",
        "Resist acid 10, cold 10, fire 10; SR 20",
        "Fort +10, Ref +10, Will +8",
        "Speed 30 ft. (6 squares)",
        "Melee +1 longsword +15/+10 (1d8+6/19-20) and",
        "bite +9 (1d6+2)",
        "Space 5 ft.; Reach 5 ft.",
        "Base Atk +10; Grp +14",
        "Abilities Str 18, Dex 17, Con 16, Int 10, Wis 12, Cha 14",
    ])

    def test_old_layout(self):
        card, actor, gaps = statblock.parse(self.OLD, "Test Beast")
        self.assertEqual((card["hp"], card["hd"], card["ac"], card["touch"], card["bab"],
                          card["initiative"], card["sr"]), (51, 6, 17, 11, 6, 2, 15))
        self.assertEqual(card["saves"], dict(fort=8, ref=7, will=3))
        self.assertEqual(card["resistance"], {"cold": 10})
        self.assertEqual(actor, {"speed": 40, "reach": 10})
        bite = card["abilities"]["Bite"]["effects"][0]
        self.assertEqual(bite, dict(op="profile", accuracy=10, dice="2d6", bonus=5, critical=19,
                                    multiplier=2, riders=[dict(kind="fire", value="1d6")],
                                    power_category="natural", offsets=[0]))
        full = card["abilities"]["Full Attack"]
        self.assertTrue(full["full_round"])
        self.assertEqual(full["effects"][1]["offsets"], [0, 0])
        self.assertEqual(full["effects"][1]["accuracy"], 5)
        breath = card["abilities"]["Breath weapon"]
        self.assertEqual(breath["effects"], [dict(op="energy", value="6d6", kind="fire",
                                                  target="other", save="ref", dc=16, half=True,
                                                  cone=30)])
        # "once every 1d4 rounds": the rolled lock, not a once-per-encounter pool.
        self.assertEqual(breath["recharge"], {"rounds": "1d4"})
        self.assertNotIn("cost", breath)
        self.assertNotIn("pools", card)
        self.assertTrue(any("improved grab" in x for x in card["omitted"]))

    def test_new_layout(self):
        card, actor, gaps = statblock.parse(self.NEW, "Test Fiend")
        self.assertEqual((card["hp"], card["hd"], card["ac"], card["bab"], card["sr"]),
                         (85, 10, 22, 10, 20))
        self.assertEqual(card["resistance"], {"acid": 10, "cold": 10, "electricity": "immune",
                                              "fire": 10})
        full = card["abilities"]["Full Attack"]["effects"]
        self.assertEqual(full[0]["offsets"], [0, -5])
        self.assertEqual((full[0]["dice"], full[0]["bonus"], full[0]["critical"]), ("1d8", 6, 19))
        self.assertIn("DR 10/good", card["omitted"])

    def test_unreadable_blocks_name_a_gap(self):
        with self.assertRaises(statblock.Unsupported) as ctx:
            statblock.parse("Some prose with no stat block.", "X")
        self.assertTrue(ctx.exception.tag.startswith("source:"))


@unittest.skipUnless(EXPORT.is_file(), "private Codex export not present")
class AgainstExport(unittest.TestCase):
    def test_committed_hashes_match_the_export(self):
        self.assertEqual(cx.verify(EXPORT), [])

    def test_committed_cards_are_the_parser_output(self):
        import rule_sources

        from importers import _source_repair

        repairs = _source_repair.load(cx.NAME)
        for key, row in cx._keyed(rule_sources.exported(EXPORT)):
            if key in cx.table() and cx.digest(row.get("full") or "") == cx.table()[key]["sha256"]:
                if "repair" in cx.table()[key] and key not in repairs:
                    continue  # the private clean scan is not on this machine
                entry, _ = cx.convert_row(row, repairs.get(key))
                self.assertEqual(dumps(entry["rule"]), dumps(cx.table()[key]["rule"]), key)


@unittest.skipUnless(NATIVE, "Rust unavailable")
class Parity(unittest.TestCase):
    """Converted creatures' rules against the control hobgoblin: identical on
    the Python reference and the Rust kernel on the same dice tape."""

    def test_converted_creatures_match_on_the_kernel(self):
        exe = kernel()
        hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
        keys, seen = parity_sample()
        self.assertGreaterEqual(len(keys), 40)
        turns, rows = 0, set()
        with bridge.native(exe, "replay"):
            for key in keys:
                report = cx.creature_report(key)
                self.assertTrue(report["ready"], (key, report["errors"]))
                # Main actions (the damage-response rule is initial).
                labels = [k for k, v in report["card"]["abilities"].items()
                          if v.get("time") != "initial"]
                for label in labels:
                    with self.subTest(row=key, rule=label):
                        state = r.start(
                            [report, copy.deepcopy(hob)],
                            [dict(id="Beast", team="a", position=[0, 0, 0], speed=30),
                             dict(id="Hob", team="b", position=[5, 0, 0], speed=30,
                                  standard=["Longsword"],
                                  dodge_override=dict(value=0, label="fixture: no Dodge"))],
                            0, scoped=True,
                        )
                        state["order"] = [0, 1]
                        state["units"][1]["native"]["hp"] = 400
                        plan = {"main": label}
                        if report["card"]["abilities"][label]["effects"][0]["op"] == "energy":
                            plan["target"] = "Hob"
                        _, live = r.step(copy.deepcopy(state), plan)
                        state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
                        a, la = r.step(copy.deepcopy(state), plan)
                        b, lb = bridge.turn(copy.deepcopy(state), plan)
                        self.assertEqual(dumps(la), dumps(lb))
                        self.assertEqual(dumps(a), dumps(b))
                        turns += 1
                        rows.add(key)
        self.assertGreaterEqual(len(rows), 40)
        for k in ("profile", "profile full", "riders", "threat range", "several swings",
                  "multiplier", "energy", "cone", "ranged", "resistance", "sr"):
            self.assertGreater(seen[k], 0, k)


if __name__ == "__main__":
    unittest.main()
