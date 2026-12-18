"""The GCS Master Library conversion (scripts/importers/gcs_gurps.py)."""

import copy
import json
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT)]

import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from importers import gcs_gurps as g  # noqa: E402
from importers import gcs_gurps_lib as lib  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"


def dumps(x):
    return json.dumps(x, sort_keys=True)


class Vendor(unittest.TestCase):
    def test_pinned_upstream(self):
        meta = lib.upstream()
        self.assertEqual(meta["commit"], "c21afe416ca3e2096c69aaa4dc01ccc6dc089616")
        self.assertGreater(len(lib.records("adq")), 4000)
        self.assertGreater(len(lib.sheets()), 300)

    def test_a_changed_file_is_refused(self):
        rel = "Library/Basic Set/Basic Set Skills.skl"
        pinned = lib.upstream()["files"][rel]
        try:
            lib.upstream()["files"][rel] = "0" * 64
            lib.load.cache_clear()
            with self.assertRaises(ValueError):
                lib.load(rel)
        finally:
            lib.upstream()["files"][rel] = pinned
            lib.load.cache_clear()


class BasicDamage(unittest.TestCase):
    def test_printed_rows(self):
        """Rows of the Basic Set damage table (B16)."""
        rows = {1: ("1d-6", "1d-5"), 10: ("1d-2", "1d"), 12: ("1d-1", "1d+2"),
                13: ("1d", "2d-1"), 20: ("2d-1", "3d+2"), 27: ("3d-1", "5d+1"),
                40: ("4d+1", "7d-1"), 50: ("5d+2", "8d-1"), 100: ("11d", "13d")}

        def text(nd):
            n, adds = nd
            return f"{n}d" + (f"{adds:+d}" if adds else "")

        for st, (thr, sw) in rows.items():
            self.assertEqual(text(lib.basic_damage(st, "thr")), thr, st)
            self.assertEqual(text(lib.basic_damage(st, "sw")), sw, st)

    def test_agrees_with_the_values_gcs_stored(self):
        """Every thrust and swing a vendored sheet stores matches, except on
        sheets whose striking damage differs from their ST (Striking ST and
        similar traits)."""
        same = differ = 0
        for _, sheet in lib.sheets():
            st = g._attr(sheet, "st")
            calc = sheet.get("calc") or {}
            if type(st) is not int or st < 1 or "thrust" not in calc:
                continue
            for mode, field in (("thr", "thrust"), ("sw", "swing")):
                n, adds = lib.basic_damage(st, mode)
                text = f"{n}d" + (f"{adds:+d}" if adds else "")
                if text == calc[field]:
                    same += 1
                else:
                    differ += 1
        self.assertGreaterEqual(same, 650)
        self.assertLess(differ, same // 8)


class Conversion(unittest.TestCase):
    def test_weapon_damage_follows_st(self):
        rules, rec = g.compile_gear("Broadsword", st=12, attack=6)
        self.assertEqual(rules["Broadsword"]["effects"],
                         [dict(op="profile", accuracy=6, dice="1d6", bonus=3)])
        self.assertTrue(rec["source"].startswith("vendor/gcs-library/Library/Basic Set/"))
        self.assertIn("GURPS wounding modifier for cut (the hybrid engine applies none)",
                      rec["omitted"])

    def test_receipt_names_st_requirement_and_other_modes(self):
        _, rec = g.compile_gear("Warhammer", st=10, attack=5)
        self.assertIn("GURPS ST requirement 12‡ (skill penalty below it, hands, readiness)",
                      rec["omitted"])
        self.assertIn("parry 0U (unbalanced)", rec["omitted"])
        _, rec = g.compile_trait("Blunt Claws")
        self.assertIn("other attack modes (usage=): Kick", rec["omitted"])

    def test_defense_bonus(self):
        rules, rec = g.compile_trait("Combat Reflexes")
        self.assertEqual(rules["Combat Reflexes"],
                         dict(time="initial", effects=[dict(
                             op="mod", stat="defense", value=1, until="encounter",
                             group="gcs.combat reflexes.defense")]))
        self.assertIn("situational modifier", rec["omitted"])

    def test_missile_spell_scales_with_energy(self):
        rules, rec = g.compile_spell("Fireball", level=14, energy=3, magery=3, attack=4,
                                     book="GURPS Magic")
        rule = rules["Fireball"]
        self.assertEqual(rule["fatigue"], 3)
        check = rule["effects"][0]
        self.assertEqual((check["op"], check["skill"]), ("native_check", 14))
        profile = check["effects"][0]
        self.assertEqual((profile["dice"], profile["damage_kind"], profile["ranged"]),
                         ("3d6", "fire", True))
        with self.assertRaises(ValueError):
            g.compile_spell("Fireball", level=14, energy=4, magery=3, book="GURPS Magic")

    def test_skill_and_technique_levels(self):
        rules, _ = g.compile_skill("Broadsword", attribute=12, points=4)
        self.assertEqual(rules["Broadsword"]["effects"][0]["skill"], 13)  # DX/A, 4 points
        rules, _ = g.compile_skill("Thaumatology", attribute=12, points=1)
        self.assertEqual(rules["Thaumatology"]["effects"][0]["skill"], 9)  # IQ/VH
        rules, rec = g.compile_technique("Acrobatic Stand", base=14, points=2)
        self.assertEqual(rules["Acrobatic Stand"]["effects"][0]["skill"], 10)  # 14-6+2, cap 14
        self.assertEqual([g.relative_level("a", p) for p in (1, 2, 4, 8, 12)], [-1, 0, 1, 2, 3])

    def test_torso_dr_becomes_a_dr_modifier(self):
        # dr_bonus on "all" per level adds to the torso DR; the eye's -1 per
        # level is another location, listed as omitted (abilities DR_MOD).
        rules, rec = g.compile_trait("Damage Resistance", level=3)
        self.assertEqual(rules["Damage Resistance"]["effects"],
                         [dict(op="mod", stat="dr", value=3, until="encounter",
                               group="gcs.damage resistance.dr")])
        self.assertIn("DR -3 on eye (the engine's DR is the torso's)", rec["omitted"])
        # Hooves' DR is on the feet only: the Trample attack converts alone.
        rules, rec = g.compile_trait("Hooves")
        self.assertEqual([e["op"] for r in rules.values() for e in r["effects"]], ["profile"])
        self.assertIn("DR +1 on foot (the engine's DR is the torso's)", rec["omitted"])

    def test_gaps_are_named(self):
        # Reflex states its extra DR+8 vs. piercing and cutting only in its
        # notes: the same gap as Monocrys's specialized dr_bonus feature.
        for name, tag in (("Monocrys Vest", "needs primitive: DR against one damage type"),
                          ("Reflex Vest", "needs primitive: DR against one damage type"),
                          ("Reflex Gloves", "needs primitive: hit-location DR"),
                          ("Mail, Light", "source: DR only on optional coverage modifiers "
                                          "(no coverage chosen)")):
            with self.assertRaises(g.Unsupported) as ctx:
                g.compile_gear(name)
            self.assertEqual(ctx.exception.tag, tag, name)
        with self.assertRaises(g.Unsupported) as ctx:
            g.compile_spell("Purify Air", level=12, book="GURPS Magic")
        self.assertEqual(ctx.exception.tag, "source: effect only in description")

    def test_every_codex_row_converts_or_names_its_gap(self):
        results = g.convert_codex()
        self.assertEqual(len(results), 474 + 263 + 557 + 112 + 204 + 472)
        counts, _ = g.summary(results)
        for kind, low in dict(skill=250, technique=95, gear=140, spell=10, trait=5,
                              creature=15).items():
            self.assertGreaterEqual(counts[kind]["converted"], low, kind)
        for x in results:
            if x["status"] != "converted":
                self.assertTrue(x["tag"], x["name"])

    def test_plugin_contract(self):
        self.assertTrue(g.codex_converted("gurps4", "gurps_gear", "GURPS Low-Tech — Weapons", "Axe"))
        self.assertFalse(g.codex_converted("35", "gurps_gear", None, "Axe"))
        self.assertIsNone(g.codex_gap("35", "spell", "SRD 3.5", "Fireball"))
        self.assertTrue(g.codex_converted("gurps4", "gurps_trait", "GURPS Basic Set: Characters",
                                          "Damage Resistance"))


class Creatures(unittest.TestCase):
    def test_card_takes_gcs_computed_values(self):
        card, _ = g.creature_card("Bugbear", fused=g.FIXTURE,
                                  book="GURPS Dungeon Fantasy Monsters 1", strict_book=True)
        self.assertIn("Dungeon Fantasy Monsters 1/Bugbear.gcs", card["source"])
        # 10 Hit Dice x (d8 + 2 Constitution); the GCS sheet's 14 is kept beside it.
        self.assertEqual((card["hp"], card["native_hp"], card["dodge"]), (65, 14, 9))
        self.assertEqual(card["defense"], 11)
        bite = card["abilities"]["Bite"]["effects"][0]
        self.assertEqual((bite["dice"], bite["bonus"], bite["accuracy"]), ("1d6", 4, 14))  # skill 16: BAB +10, Strength 18
        club = card["abilities"]["Knobbed Club (Swung)"]["effects"][0]
        self.assertEqual((club["dice"], club["bonus"]), ("1d6", 4))  # Player's Handbook club
        self.assertEqual((card["attributes"]["str"], card["ac"]), (18, 14))
        self.assertFalse(card["reviewed"])
        with self.assertRaises(ValueError):
            g.creature_card("Bugbear", fused=None)

    def test_extra_attack_swings_more_than_once(self):
        card, _ = g.creature_card("Troll", fused=g.FIXTURE,
                                  book="GURPS Dungeon Fantasy Monsters 1", strict_book=True)
        extra = [v for k, v in card["abilities"].items() if "Extra Attack" in k]
        self.assertEqual(extra[0]["effects"][0]["offsets"], [0, 0, 0])

    def test_other_book_statblocks_do_not_bind(self):
        result = g.convert_row("gurps_creature", "GURPS Dungeon Fantasy 5 - Allies", "Bear")
        self.assertEqual(result["tag"], "source: GCS statblock is from another book")

    def test_fight_sheet_hook(self):
        report, actor, notes = g.fight_sheet("troll-gcs")
        self.assertTrue(report["ready"], report["errors"])
        self.assertEqual(notes[0], g.FIXTURE_LABEL)
        self.assertIsNone(g.fight_sheet("no-such-creature-gcs"))


def same_turn(test, exe, state, plan):
    _, live = r.step(copy.deepcopy(state), plan)
    state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
    a, la = r.step(copy.deepcopy(state), plan)
    with bridge.native(exe, "replay"):
        b, lb = bridge.turn(copy.deepcopy(state), plan)
    test.assertEqual(dumps(la), dumps(lb))
    test.assertEqual(dumps(a), dumps(b))
    return la


def sample(results):
    """Every converted trait, spell and gear row, and every fourth skill and
    technique row: all effect kinds the converter emits."""
    out, seen = [], Counter()
    for x in results:
        if x["status"] != "converted" or x["kind"] == "creature":
            continue
        seen[x["kind"]] += 1
        if x["kind"] in ("skill", "technique") and seen[x["kind"]] % 4:
            continue
        out.append(x)
    return out


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Converted rules held or used by the control hobgoblin against the
    evoker: identical logs and states on the Python reference and the kernel."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def test_converted_rows_match_on_the_kernel(self):
        base = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
        evoker = characters.compile_files([CONTROLS / "evoker.json"])
        tmp = ROOT / "tests" / "_gcs_wielder.json"
        kinds = Counter()
        ops = Counter()
        try:
            for x in sample(g.convert_codex()):
                sheet = copy.deepcopy(base)
                for label, rule in x["rules"].items():
                    sheet["abilities"]["GCS " + label] = rule
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                report = characters.compile_files([tmp])
                self.assertTrue(report["ready"], (x["name"], report["errors"]))
                label, rule = next(iter(x["rules"].items()))
                plan = {} if rule["time"] == "initial" else {"main": "GCS " + label}
                for seed in range(2):
                    with self.subTest(kind=x["kind"], row=x["name"], seed=seed):
                        state = r.start(
                            [copy.deepcopy(evoker), copy.deepcopy(report)],
                            [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30,
                                  living=True, dodge_override=dict(value=0, label="fixture: no Dodge")),
                             dict(id="Hob", team="b", position=[5, 0, 0], speed=30,
                                  standard=["Longsword"])],
                            seed, scoped=True,
                        )
                        state["order"] = [1, 0]
                        for u in state["units"]:
                            u["native"]["hp"] = 60
                        log = same_turn(self, self.exe, state, plan)
                        if plan:
                            # A multi-second spell starts its casting on the
                            # first turn (abilities.validate_seconds).
                            key = "casting" if rule.get("seconds") else "ability"
                            self.assertTrue(any(e.get(key) == plan["main"]
                                                for e in log["events"]))
                        else:
                            groups = {m["group"] for m in state["units"][1]["mods"]}
                            self.assertTrue(any(gr.startswith("gcs.") for gr in groups))
                kinds[x["kind"]] += 1
                ops.update(e["op"] for e in rule["effects"])
        finally:
            tmp.unlink(missing_ok=True)
        self.assertGreaterEqual(sum(kinds.values()), 30)
        self.assertEqual(set(kinds), {"trait", "gear", "spell", "skill", "technique"})
        self.assertEqual(set(ops), {"profile", "mod", "native_check"})

    def test_creature_cards_match_on_the_kernel(self):
        """Every GCS sheet that converts: its first attack, and its Extra
        Attack rule, against the control hobgoblin (fixture d20 values)."""
        hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
        tmp = ROOT / "tests" / "_gcs_creature.json"
        turns = 0
        try:
            for name in sorted(set(g.creature_names().values())):
                card, _ = g.creature_card(name, fused=g.FIXTURE)
                card["reviewed"] = True
                tmp.write_text(json.dumps(card), encoding="utf8")
                report = characters.compile_files([tmp])
                self.assertTrue(report["ready"], (name, report["errors"]))
                labels = [k for k in card["abilities"] if "Extra Attack" not in k][:1] + [
                    k for k in card["abilities"] if "Extra Attack" in k][:1]
                for label in labels:
                    with self.subTest(creature=name, attack=label):
                        state = r.start(
                            [report, copy.deepcopy(hob)],
                            [dict(id="Beast", team="a", position=[0, 0, 0], speed=30),
                             dict(id="Hob", team="b", position=[5, 0, 0], speed=30,
                                  standard=["Longsword"],
                                  dodge_override=dict(value=0, label="fixture: no Dodge"))],
                            0, scoped=True,
                        )
                        state["order"] = [0, 1]
                        state["units"][1]["native"]["hp"] = 200
                        log = same_turn(self, self.exe, state, {"main": label})
                        self.assertTrue(any(e.get("ability") == label for e in log["events"]))
                        turns += 1
        finally:
            tmp.unlink(missing_ok=True)
        self.assertGreater(turns, 250)


if __name__ == "__main__":
    unittest.main()
