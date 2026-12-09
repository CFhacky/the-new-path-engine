"""PRC8 NWScript spells converted to engine rules (scripts/importers/prc8_spells.py)."""

import copy
import json
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")]

import abilities as a_  # noqa: E402
import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402
from test_native_turn import refusal  # noqa: E402

from scripts.importers import prc8_spells as p  # noqa: E402
from scripts.importers.prc8_spells_lib import interp, names, nss, sources  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"


def dumps(x):
    return json.dumps(x, sort_keys=True)


def converted():
    return sorted((r for r in p.convert_codex().values() if r["status"] == "converted"),
                  key=lambda r: (r["family"], r["name"]))


class Source(unittest.TestCase):
    def test_vendor_is_the_pinned_upstream(self):
        meta = sources.upstream()
        self.assertEqual(meta["commit"], "0942a8bc1e1a329801bba28310e2b0af211a3c1a")
        for rel in ("nwn/nwnprc/trunk/2das/spells.2da",
                    "nwn/nwnprc/trunk/tlk/prc8_consortium.tlk.xml",
                    "nwn/nwnprc/trunk/spells/nw_s0_fireball.nss"):
            self.assertEqual(sources.digest(sources.VENDOR / rel), meta["files"][rel], rel)

    def test_parser_reads_every_spell_script(self):
        for folder in ("spells", "epicspellscripts", "include"):
            for path in sorted((sources.TRUNK / folder).glob("*.nss")):
                with self.subTest(path=path.name):
                    nss.parse(sources.read(path))

    def test_names_resolve_through_class_tables(self):
        # Bioware rows have no vendored name string; the class spellbook row
        # (Sorcerer_Melfs_Acid_Arrow) names the real row it casts.
        self.assertEqual(names.lookup("Acid Arrow")[0], 115)
        self.assertEqual(sources.spells_2da()[115]["ImpactScript"], "NW_S0_AcidArrow")
        self.assertIn("lesser orb of cold", names.variants("Orb Of Cold, Lesser"))
        self.assertEqual(names.variants("Death'S Call"), {"deaths call"})


class Extraction(unittest.TestCase):
    def run_spell(self, name, level, world="enemy"):
        rid = names.lookup(name)[0]
        real, path = names.script_rows()[rid]
        return interp.execute(path, level, real, world, p.label_ids()).apps

    def test_fireball_is_a_reflex_half_burst_capped_at_ten_dice(self):
        rule, receipt = p.compile_row(names.lookup("Fireball")[0], 14, spell_level=3,
                                      concentration=17, cost={"slot3": 1}, dc=17)
        (e,) = rule["effects"]
        self.assertEqual(e, dict(op="energy", value="10d6", kind="fire", target="other",
                                 sr=True, cl=14, save="ref", dc=17, half=True, radius=20,
                                 center="other", max_range=960))
        self.assertTrue(receipt["source"].startswith("vendor/prc8/nwn/nwnprc/trunk/spells/"))

    def test_scaling_follows_the_script(self):
        apps = self.run_spell("Scorching Ray", 11)
        self.assertEqual(sum(1 for a in apps if a["prims"][0]["k"] == "damage"), 3)
        self.assertEqual(str(apps[0]["prims"][0]["amount"]), "4d6")
        rule, _ = p.compile_row(names.lookup("Magic Missile")[0], 9, spell_level=1,
                                concentration=12, cost={"slot1": 1})
        self.assertEqual(rule["effects"][0]["packets"], 5)

    def test_cast_contract(self):
        rid = names.lookup("Fireball")[0]
        with self.assertRaises(ValueError):
            p.compile_row(rid, 5, spell_level=3, concentration=8, cost={"slot3": 1})
        with self.assertRaises(ValueError):
            p.compile_row(rid, 5, spell_level=3, concentration=8, cost={"slot3": 1}, dc=15,
                          attack=3)
        with self.assertRaises(ValueError):
            p.compile_row(rid, 0, spell_level=3, concentration=8, cost={"slot3": 1}, dc=15)

    def test_gaps_are_named(self):
        results = list(p.convert_codex().values())
        for item in results:
            if item["status"] == "unsupported":
                self.assertTrue(item["tag"], item["name"])
        tags = Counter(i["tag"] for i in results if i["status"] == "unsupported")
        # Areas of effect convert, or name what their scripts need.
        self.assertNotIn("needs primitive: persistent area of effect", tags)
        self.assertIn("needs primitive: wall (persistent area of effect)", tags)
        # EffectDazed is the dazed modifier: Stinking Cloud names its area instead.
        self.assertNotIn("needs primitive: EffectDazed", tags)
        stinking = [i for i in results if i["name"] == "Stinking Cloud"]
        self.assertEqual([i["tag"] for i in stinking],
                         ["needs primitive: area script effect on every creature inside"])

    def test_converted_rules_validate(self):
        from abilities import validate_effect

        items = converted()
        self.assertGreaterEqual(len(items), 30)
        for item in items:
            with self.subTest(spell=item["name"]):
                for e in item["rule"]["effects"]:
                    validate_effect(e, set(item["rule"]["cost"]))

    def test_existing_adapters_keep_priority(self):
        for name in ("Fireball", "Magic Missile", "Burning Hands", "Cure Light Wounds"):
            self.assertFalse(p.codex_converted("35", "spell", "SRD 3.5", name), name)

    def test_import_report_matches_the_converter(self):
        doc = (ROOT / "migration" / "IMPORT_prc8_spells.md").read_text(encoding="utf8")
        start = doc.index("<!-- generated: python scripts/importers/prc8_spells.py --markdown -->")
        end = doc.index("<!-- end generated -->")
        block = doc[start:end].split("\n", 1)[1].strip()
        self.assertEqual(block, p.markdown())

    def test_checked_in_index_matches_the_converter(self):
        self.assertEqual(json.loads(p.INDEX.read_text(encoding="utf8")), p.build_index())


# Creature types for the type-filtered spells (migration/CREATURE_TYPES.md).
# The hobgoblin is "Medium Humanoid (Goblinoid)" (MM1 p.154, the control
# sheet's source); the evoker is a constructed human. On odd seeds the target
# is an undead fixture so the undead-only and by_type branches run too.
EVOKER_TYPE = {"type": "humanoid", "subtypes": ["human"]}
HOB_TYPE = {"type": "humanoid", "subtypes": ["goblinoid"]}
UNDEAD_FIXTURE = {"type": "undead", "subtypes": []}


def set_types(state, seed):
    state["sheets"][0]["card"]["type"] = dict(EVOKER_TYPE)
    state["sheets"][1]["card"]["type"] = dict(UNDEAD_FIXTURE if seed % 2 else HOB_TYPE)


def duel(sheet, seed, label=None, receipt=None):
    report = characters.compile_files([sheet])
    assert report["ready"], report["errors"]
    if label:
        # The casting record a sheet's opt-in would add (see compile_entry).
        report.setdefault("castings", {})[label] = dict(
            level=receipt["spell_level"], concentration=receipt["concentration"])
    hob = characters.compile_files([CONTROLS / "hobgoblin-warrior.json"])
    state = r.start(
        [report, hob],
        [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30, living=True),
         dict(id="Hob", team="b", position=[10, 0, 0], speed=30, standard=["Longsword"],
              flat_footed=True,
              dodge_override=dict(value=0, label="spell fixture: target has no Dodge"))],
        seed, scoped=True,
    )
    state["order"] = [0, 1]
    for u in state["units"]:
        u["native"]["hp"] = 60
    state["units"][0]["native"]["hp"] = 6
    set_types(state, seed)
    return state


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Every converted spell compiles onto the evoker control sheet, and its
    first turn against the control hobgoblin is the same on the Python
    reference and the Rust kernel."""

    @classmethod
    def setUpClass(cls):
        cls.exe = kernel()

    def same_turn(self, state, plan):
        _, live = r.step(copy.deepcopy(state), plan)
        state["tape"], state["cursor"] = [list(f) for f in live["dice"]], 0
        a, la = r.step(copy.deepcopy(state), plan)
        with bridge.native(self.exe, "replay"):
            b, lb = bridge.turn(copy.deepcopy(state), plan)
        self.assertEqual(dumps(la), dumps(lb))
        self.assertEqual(dumps(a), dumps(b))
        return la

    def test_converted_spells_match_on_the_kernel(self):
        base = json.loads((CONTROLS / "evoker.json").read_text(encoding="utf8"))
        tmp = ROOT / "tests" / "_prc8_spell_sheet.json"
        kinds = Counter()
        try:
            for item in converted():
                label = "PRC8 " + item["name"]
                sheet = copy.deepcopy(base)
                sheet["abilities"][label] = copy.deepcopy(item["rule"])
                for pool in item["rule"]["cost"]:
                    sheet["pools"].setdefault(pool, {"max": 3, "reset": "day"})
                tmp.write_text(json.dumps(sheet), encoding="utf8")
                if any(e.get("op") == "mod" and e["stat"].removesuffix("_set") in a_.ABILITIES
                       for e in item["rule"]["effects"]):
                    # The control sheets carry no base scores: both engines refuse,
                    # never default (tests/test_ability_scores.py plays scores on
                    # bestiary cards).
                    with self.subTest(spell=item["name"]):
                        state = duel(tmp, 0, label, item["receipt"])
                        state["tape"], state["cursor"] = [], 0
                        ref = refusal(r.step, copy.deepcopy(state), {"main": label})
                        with bridge.native(self.exe, "replay"):
                            kern = refusal(bridge.turn, copy.deepcopy(state), {"main": label})
                        self.assertEqual(ref, ("missing base score", True))
                        self.assertEqual(kern, ref)
                    kinds[item["kind"]] += 1
                    continue
                for seed in range(3):
                    with self.subTest(spell=item["name"], seed=seed):
                        log = self.same_turn(duel(tmp, seed, label, item["receipt"]),
                                             {"main": label})
                        self.assertTrue(any(e.get("ability") == label for e in log["events"]),
                                        log["events"][:5])
                kinds[item["kind"]] += 1
        finally:
            tmp.unlink(missing_ok=True)
        self.assertGreaterEqual(sum(kinds.values()), 30)
        self.assertGreaterEqual(len(kinds), 5)


if __name__ == "__main__":
    unittest.main()
