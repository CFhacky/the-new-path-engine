"""PRC8 mysteries, utterances, invocations, soulmelds and vestiges: the
vendored NWScript traced to engine rules, and kernel parity for every rule
that converts."""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT)]

import abilities as a_  # noqa: E402
import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402
from test_native_turn import refusal  # noqa: E402
from scripts.importers import prc8_othersystems as p  # noqa: E402
from scripts.importers.prc8_othersystems_lib import catalog, nss, source, trace  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"


def dumps(x):
    return json.dumps(x, sort_keys=True)


def converted_rules():
    """(family, name, variant, rule) for every converted variant."""
    for family in p.FAMILIES:
        for item in p.convert(family):
            if item["status"] != "converted":
                continue
            for v in item["variants"]:
                yield family, item["name"], v["variant"], v["rule"], v["receipt"]


class Vendor(unittest.TestCase):
    def test_sources_are_pinned(self):
        self.assertEqual(source.commit(), "0942a8bc1e1a329801bba28310e2b0af211a3c1a")
        used = set()
        for family in p.FAMILIES:
            for entry in catalog.entries(family).values():
                used.update(v["script"] for v in entry["variants"])
        self.assertGreater(len(used), 300)
        for rel in sorted(used):
            source.read_bytes(rel)  # raises when the bytes differ from the pin

    def test_catalog_follows_the_game_tables(self):
        life = catalog.lookup("mystery", "Life Fades")
        self.assertEqual([v["script"].rsplit("/", 1)[1] for v in life["variants"]],
                         ["shd_myst_lifefds.nss"])
        flesh = catalog.lookup("mystery", "Flesh Fails")
        self.assertEqual([v["label"] for v in flesh["variants"]],
                         ["Shadowcaster_FleshFails_Str", "Shadowcaster_FleshFails_Dex",
                          "Shadowcaster_FleshFails_Con"])
        edge = catalog.lookup("utterance", "Defensive Edge")
        self.assertEqual([v["label"] for v in edge["variants"]],
                         ["DefensiveEdge_Normal", "DefensiveEdge_Reverse"])
        self.assertEqual(catalog.lookup("vestige", "Amon")["name"], "Amon")
        self.assertEqual(catalog.lookup("utterance", "Inertia Surge")["name"], "Inertial Surge")
        self.assertIsNone(catalog.lookup("mystery", "Black Candle"))


class Interpreter(unittest.TestCase):
    def run_text(self, text, **world_kw):
        from scripts.importers.prc8_othersystems_lib import world

        unit = nss.Parser(nss.lex(text)).unit()
        w = world.World(system="mystery", spell_id=1, level=world_kw.get("level", 8),
                        dc=world_kw.get("dc", 15))
        m = trace.Machine.__new__(trace.Machine)
        m.functions, m.consts = unit["functions"], unit["consts"]
        m.world, m.handlers = w, world.handlers(w)
        m.trace, m.context, m.steps, m.depth = trace.Trace(), (), 0, 0
        m.const_cache, m.area_iterated = {}, set()
        return m.run()

    def test_random_plus_one_is_a_die_and_saves_guard_effects(self):
        t = self.run_text("""
            void main() {
                object oTarget = PRCGetSpellTargetObject();
                int i; int nDam = 0;
                for (i = 0; i < 3; i++) nDam += Random(6) + 1;
                if (!PRCDoResistSpell(OBJECT_SELF, oTarget, 10)) {
                    if (PRCMySavingThrow(SAVING_THROW_FORT, oTarget, 15)) nDam /= 2;
                    ApplyEffectToObject(DURATION_TYPE_INSTANT,
                        EffectDamage(nDam, DAMAGE_TYPE_FIRE), oTarget);
                }
            }""")
        self.assertEqual(t.gaps, [])
        (app,) = t.applications
        amount = app.effect.atoms[0][1][0]
        self.assertIsInstance(amount, trace.SaveHalf)
        self.assertEqual(amount.value, trace.Dice(((6, 3),)))
        self.assertEqual([c.kind for c in app.context], ["sr"])

    def test_undecidable_branches_are_marked(self):
        t = self.run_text("""
            void main() {
                if (GetAbilityModifier(ABILITY_CHARISMA) > 2)
                    ApplyEffectToObject(DURATION_TYPE_PERMANENT, EffectACIncrease(2), OBJECT_SELF);
            }""")
        (app,) = t.applications
        self.assertEqual(app.context[0].kind, "uncertain")


class Conversion(unittest.TestCase):
    def test_defensive_edge_normal_and_reverse(self):
        rule, receipt = p.compile_entry("utterance", "Defensive Edge", level=6,
                                        cost={"slot1": 1}, concentration=9)
        self.assertEqual(receipt["casting"], dict(level=1, concentration=9))
        self.assertEqual(rule["effects"], [dict(
            op="mod", stat="ac", value=1, group="prc8.utterance.defensiveedge_normal.ac.0",
            until="end", turns=5)])
        self.assertTrue(rule["verbal"])
        self.assertEqual(receipt["source"],
                         "vendor/prc8/nwn/nwnprc/trunk/newspellbook/true_utr_defedge.nss@0942a8bc1e1a")
        rev, _ = p.compile_entry("utterance", "Defensive Edge", level=6, cost={"slot1": 1},
                                 concentration=9, variant="DefensiveEdge_Reverse")
        self.assertEqual(rev["effects"], [dict(
            op="mod", stat="ac", value=-1, group="prc8.utterance.defensiveedge_reverse.ac.0",
            until="end", turns=5, target="other", sr=True, cl=6)])

    def test_soulmeld_reads_invested_essentia(self):
        for essentia, ac in ((0, 2), (1, 3), (3, 5)):
            rule, receipt = p.compile_entry("soulmeld", "Ankheg Breastplate", level=5,
                                            essentia=essentia)
            self.assertEqual(rule["time"], "initial")
            self.assertEqual([(e["stat"], e["value"], e["until"]) for e in rule["effects"]],
                             [("ac", ac, "encounter")])

    def test_gaps_name_the_missing_primitive(self):
        cases = {
            ("mystery", "Life Fades"): "untyped damage on a touch attack",
            ("mystery", "Flesh Fails"): "modifier delivered by a touch attack",
            ("mystery", "Black Fire"): "persistent area effect",
            ("soulmeld", "Behir Gorget"): "energy resistance",
        }
        for (family, name), tag in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(p.Unsupported) as ctx:
                    p.compile_entry(family, name, level=9, dc=16, attack=6, cost={"slot1": 1},
                                    essentia=1, concentration=9)
                self.assertEqual(ctx.exception.tag, tag)

    def test_dazed_converts(self):
        """Temporal Twist's reverse (true_utr_tmptwst.nss:86-96): EffectDazed
        for RoundsToSeconds(1) on a failed Will save, behind spell resistance,
        is the engine's dazed modifier."""
        rule, _ = p.compile_entry("utterance", "Temporal Twist", level=9, dc=16, attack=6,
                                  cost={"slot1": 1}, essentia=1, concentration=9,
                                  variant="TemporalTwist_Reverse")
        [effect] = rule["effects"]
        self.assertEqual({k: effect[k] for k in ("op", "stat", "value", "turns", "save", "sr")},
                         dict(op="mod", stat="dazed", value=1, turns=1, save="will", sr=True))

    def test_skill_modifiers_convert(self):
        """Universal Aptitude's EffectSkillIncrease(SKILL_ALL_SKILLS, 5) is a
        skill.* modifier for the utterance's duration."""
        rule, _ = p.compile_entry("utterance", "Universal Aptitude", level=9, dc=16, attack=6,
                                  cost={"slot1": 1}, essentia=1, concentration=9)
        self.assertEqual([(e["stat"], e["value"]) for e in rule["effects"]], [("skill.*", 5)])

    def test_every_entry_converts_or_names_its_gap(self):
        total = 0
        for family in p.FAMILIES:
            for item in p.convert(family):
                total += 1
                if item["status"] == "converted":
                    p._validate(item["rule"])
                else:
                    self.assertTrue(item["tag"], item["name"])
        self.assertGreater(total, 350)

    def test_codex_rows(self):
        self.assertTrue(p.codex_converted("35", "mystery", "Tome of Magic (Shadow Magic)",
                                          "Steel Shadows"))
        self.assertTrue(p.codex_converted("35", "utterance", "Tome of Magic (Truename Magic)",
                                          "Knight�s Puissance"))
        self.assertFalse(p.codex_converted("35", "mystery", "Tome of Magic (Shadow Magic)",
                                           "Life Fades"))
        self.assertEqual(p.codex_gap("35", "mystery", "x", "Black Candle"), p.NO_ENTRY)
        self.assertEqual(p.codex_gap("35", "mystery", "x", "Life Fades"),
                         "untyped damage on a touch attack")
        # Spell rows are never claimed: no Codex book here prints invocations.
        self.assertFalse(p.codex_converted("35", "spell", "Spell Compendium", "Wall of Gloom"))
        self.assertIsNone(p.codex_gap("35", "feat", "x", "Power Attack"))


class Report(unittest.TestCase):
    def test_import_report_matches_the_converter(self):
        text = (ROOT / "migration" / "IMPORT_prc8_othersystems.md").read_text(encoding="utf8")
        marker = "<!-- generated: python -m scripts.importers.prc8_othersystems --markdown -->"
        start = text.index(marker)
        body = text[text.index("\n", start) + 1:text.index("<!-- end generated -->")]
        self.assertEqual(body.rstrip("\n"), p.markdown())


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
    """Every converted rule, each variant, three seeds: the first turn is the
    same on the Python reference and on the kernel."""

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

    def refused_alike(self, reports, label, receipt, passive):
        """The control sheets carry no base scores, so an ability-score rule is
        refused alike by both engines, never defaulted (tests/test_ability_scores.py
        plays scores on bestiary cards)."""
        actors = [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30, living=True),
                  dict(id="Hob", team="b", position=[10, 0, 0], speed=30)]
        with self.subTest(entry=label):
            if passive:
                with self.assertRaisesRegex(ValueError, "missing base score"):
                    r.start(copy.deepcopy(reports), actors, 0, scoped=True)
                return
            actors[0]["spells"] = {label: receipt["casting"]}
            state = r.start(copy.deepcopy(reports), actors, 0, scoped=True)
            state["order"], state["tape"], state["cursor"] = [0, 1], [], 0
            plan = {"main": label}
            ref = refusal(r.step, copy.deepcopy(state), plan)
            with bridge.native(self.exe, "replay"):
                kern = refusal(bridge.turn, copy.deepcopy(state), plan)
            self.assertEqual(ref, ("missing base score", True))
            self.assertEqual(kern, ref)

    def test_converted_rules_match_on_the_kernel(self):
        evoker = json.loads((CONTROLS / "evoker.json").read_text(encoding="utf8"))
        hob = json.loads((CONTROLS / "hobgoblin-warrior.json").read_text(encoding="utf8"))
        tmp = [ROOT / "tests" / f"_prc8os_unit{k}.json" for k in range(2)]
        kinds = set()
        count = 0
        try:
            for family, name, variant, rule, receipt in converted_rules():
                label = "PRC8 " + variant
                passive = rule["time"] == "initial"
                sheets = [copy.deepcopy(evoker), copy.deepcopy(hob)]
                for sheet in sheets if passive else sheets[:1]:
                    sheet["abilities"][label] = copy.deepcopy(rule)
                for sheet, path in zip(sheets, tmp):
                    path.write_text(json.dumps(sheet), encoding="utf8")
                reports = [characters.compile_files([path]) for path in tmp]
                for report in reports:
                    self.assertTrue(report["ready"], (name, report["errors"]))
                if any(e.get("op") == "mod" and e["stat"].removesuffix("_set") in a_.ABILITIES
                       for e in rule["effects"]):
                    self.refused_alike(reports, label, receipt, passive)
                    count += 1
                    continue
                for seed in range(3):
                    with self.subTest(family=family, entry=name, variant=variant, seed=seed):
                        state = r.start(
                            copy.deepcopy(reports),
                            [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30,
                                  living=True,
                                  dodge_override=dict(value=0, label="fixture: no Dodge")),
                             dict(id="Hob", team="b", position=[10, 0, 0], speed=30,
                                  standard=["Longsword"], flat_footed=True,
                                  dodge_override=dict(value=0, label="fixture: no Dodge"))],
                            seed, scoped=True,
                        ) if passive else r.start(
                            copy.deepcopy(reports),
                            [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30,
                                  living=True, spells={label: receipt["casting"]},
                                  dodge_override=dict(value=0, label="fixture: no Dodge")),
                             dict(id="Hob", team="b", position=[10, 0, 0], speed=30,
                                  standard=["Longsword"], flat_footed=True,
                                  dodge_override=dict(value=0, label="fixture: no Dodge"))],
                            seed, scoped=True,
                        )
                        for u in state["units"]:
                            u["native"]["hp"] = 60
                        if passive:
                            state["order"] = [1, 0]
                            for u in state["units"]:
                                self.assertTrue(any(m["group"].startswith("prc8.")
                                                    for m in u["mods"]))
                            self.same_turn(state, {})
                        else:
                            state["order"] = [0, 1]
                            log = self.same_turn(state, {"main": label})
                            self.assertTrue(any(e.get("ability") == label
                                                for e in log["events"]), log["events"])
                for e in rule["effects"]:
                    kinds.add((e["op"], e.get("stat"), e.get("target", "self")))
                count += 1
        finally:
            for path in tmp:
                path.unlink(missing_ok=True)
        self.assertGreaterEqual(count, 15)
        self.assertGreaterEqual(len(kinds), 6)


if __name__ == "__main__":
    unittest.main()
