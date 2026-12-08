"""Recovered-text GURPS Codex rows (scripts/importers/recovered_gurps.py).

The table tests run from the committed table (numbers and receipts only). The
export tests need the owner's private Codex export (CODEX_EXPORT, or
private/codex-build/engine_data.json beside the repository) and skip without
it, as on CI. The kernel tests need Rust and skip without it.
"""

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
import importers  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from importers import recovered_gurps as g  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"
EXPORT = g.default_export()
HAVE_EXPORT = EXPORT.is_file()
NO_EXPORT = f"private Codex export not on this machine ({EXPORT}); set CODEX_EXPORT to run"


def dumps(x):
    return json.dumps(x, sort_keys=True)


def converted(kind=None):
    return [x for x in g.convert_codex()
            if x["status"] == "converted" and (kind is None or x["kind"] == kind)]


class Table(unittest.TestCase):
    def test_table_holds_numbers_receipts_and_gaps_only(self):
        t = g.table()
        self.assertEqual(Counter(k.split("|")[0] for k in t),
                         {"gurps3e_item": 455, "gurps3e_spell": 394, "gurps_creature": 25})
        for k, e in t.items():
            self.assertRegex(e["sha256"], r"^[0-9a-f]{64}$", k)
            self.assertLessEqual(set(e), {"sha256", "page", "spec", "gap", "detail"}, k)
            self.assertTrue(("spec" in e) != ("gap" in e), k)
            if "gap" in e:
                self.assertRegex(e["gap"], r"^(needs primitive|source|innate attack idiom): ", k)

    def test_every_converted_entry_validates(self):
        rows = converted()
        self.assertEqual(Counter(x["kind"] for x in rows), {"creature": 12, "spell": 6})
        for x in rows:
            for rule in x["rules"].values():
                for e in rule["effects"]:
                    abilities.validate_effect(e, set())

    def test_creature_cards_compile_like_sheets(self):
        for fighter, (name, book) in g.creature_names().items():
            with self.subTest(fighter=fighter):
                report = g.creature_report(name, book, reviewed=True)
                self.assertTrue(report["ready"], report["errors"])
                self.assertTrue(report["card"]["abilities"])

    def test_spell_shape_and_energy(self):
        x = next(x for x in converted("spell") if x["name"] == "Fireball")
        (rule,) = x["rules"].values()
        self.assertEqual((rule["fatigue"], rule["effects"][0]["op"]), (1, "native_check"))
        profile = rule["effects"][0]["effects"][0]
        self.assertEqual((profile["dice"], profile["damage_kind"], profile["max_range"]),
                         ("1d6", "fire", 150))
        spec = g.table_entry("gurps3e_spell", "Fireball")["spec"]
        three = g.spell_rules("Fireball", spec, level=12, energy=3, attack=5)["Fireball"]
        self.assertEqual(three["effects"][0]["effects"][0]["dice"], "3d6")
        with self.assertRaises(ValueError):
            g.spell_rules("Fireball", spec, level=12, energy=4, attack=5)

    def test_plugin_contract(self):
        self.assertIn(g, importers.converters())
        self.assertTrue(g.codex_converted("gurps 3e", "gurps3e_spell", "GURPS Magic (3e)", "Fireball"))
        self.assertFalse(g.codex_converted("gurps4", "gurps3e_spell", "GURPS Magic (3e)", "Fireball"))
        self.assertTrue(g.codex_converted("gurps4", "gurps_creature", "GURPS Fantasy", "Manticore"))
        self.assertEqual(g.codex_gap("gurps 3e", "gurps3e_spell", "GURPS Magic (3e)", "Explosive Fireball"),
                         "needs primitive: explosion (damage in adjacent hexes)")
        # Rows that had text before the recovery are not this module's.
        self.assertIsNone(g._result("gurps3e_spell", "GURPS Magic (3e)", "no such recovered row"))

    def test_fight_sheet_hook(self):
        report, actor, notes = g.fight_sheet("manticore-rec")
        self.assertTrue(report["ready"], report["errors"])
        self.assertEqual(notes[0], g.FIXTURE_LABEL)
        self.assertIsNone(g.fight_sheet("no-such-creature-rec"))


@unittest.skipUnless(HAVE_EXPORT, NO_EXPORT)
class Export(unittest.TestCase):
    def test_table_rebuilds_from_the_export(self):
        self.assertEqual(g.verify(EXPORT), [])

    def test_only_recovered_rows_are_keyed(self):
        rows = g.recovered_rows(EXPORT)
        self.assertEqual({g.key(r["fam"], r["book"], r["name"]) for r in rows}, set(g.table()))


def same_turn(test, exe, state, plan):
    _, live = r.step(copy.deepcopy(state), plan)
    state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
    a, la = r.step(copy.deepcopy(state), plan)
    with bridge.native(exe, "replay"):
        b, lb = bridge.turn(copy.deepcopy(state), plan)
    test.assertEqual(dumps(la), dumps(lb))
    test.assertEqual(dumps(a), dumps(b))
    return a, la


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Converted rows on the Python reference and the Rust kernel: identical
    logs and states for the same dice tape."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def test_spells_match_on_the_kernel(self):
        base = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
        evoker = characters.compile_files([CONTROLS / "evoker.json"])
        tmp = ROOT / "tests" / "_recovered_gurps_wielder.json"
        kinds = Counter()
        try:
            for x in converted("spell"):
                sheet = copy.deepcopy(base)
                (label, rule), = x["rules"].items()
                sheet["abilities"]["R " + label] = rule
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                report = characters.compile_files([tmp])
                self.assertTrue(report["ready"], (x["name"], report["errors"]))
                plan = {"main": "R " + label}
                for seed in range(3):
                    with self.subTest(row=x["name"], seed=seed):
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
                        _, log = same_turn(self, self.exe, state, plan)
                        self.assertTrue(any(e.get("ability") == plan["main"] for e in log["events"]))
                kinds[rule["effects"][0]["effects"][0].get("damage_kind")] += 1
        finally:
            tmp.unlink(missing_ok=True)
        self.assertEqual(kinds, {"fire": 2, "electricity": 1, None: 3})

    def test_creatures_fight_on_the_kernel(self):
        """Each converted creature against the control hobgoblin: every attack
        once, then a short fight of alternating turns, all identical."""
        hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
        turns = 0
        for fighter, (name, book) in sorted(g.creature_names().items()):
            report = g.creature_report(name, book, reviewed=True)
            self.assertTrue(report["ready"], (name, report["errors"]))
            labels = list(report["card"]["abilities"])
            state = r.start(
                [report, copy.deepcopy(hob)],
                [dict(id="Beast", team="a", position=[0, 0, 0], speed=30),
                 dict(id="Hob", team="b", position=[5, 0, 0], speed=30, standard=["Longsword"],
                      dodge_override=dict(value=0, label="fixture: no Dodge"))],
                0, scoped=True,
            )
            state["order"] = [0, 1]
            state["units"][1]["native"]["hp"] = 200
            for label in labels:
                with self.subTest(creature=fighter, attack=label):
                    _, log = same_turn(self, self.exe, copy.deepcopy(state), {"main": label})
                    self.assertTrue(any(e.get("ability") == label for e in log["events"]))
                    turns += 1
            with self.subTest(creature=fighter, fight="short"):
                for _ in range(4):  # beast, hob, beast, hob
                    if state.get("winner") is not None:
                        break
                    i = state["order"][state["index"] % len(state["order"])]
                    plan = {"main": labels[0]} if state["actors"][i]["id"] == "Beast" else {}
                    state, _ = same_turn(self, self.exe, copy.deepcopy(state), plan)
                    state.pop("tape", None)
                    state.pop("cursor", None)
                    turns += 1
        self.assertGreaterEqual(turns, 12 * 5)


if __name__ == "__main__":
    unittest.main()
