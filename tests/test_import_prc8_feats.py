"""PRC8 feats (vendor/prc8): prerequisites, idiom mappings, Codex coverage and
kernel parity of every converted feat."""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]

import characters  # noqa: E402
import kernel_bridge as bridge  # noqa: E402
import roster as r  # noqa: E402
import rule_sources  # noqa: E402
from importers import prc8_feats as p  # noqa: E402
from importers.prc8_feats_lib import effects, index, nss, source  # noqa: E402
from native_gate import NATIVE, kernel  # noqa: E402

CONTROLS = ROOT / "examples" / "characters" / "controls"


def dumps(x):
    return json.dumps(x, sort_keys=True)


@__import__("functools").lru_cache(maxsize=1)
def codex_rows():
    return [dict(family=row["fam"], book=row.get("book"), name=row["name"])
            for row in rule_sources.registry()
            if rule_sources.edition(row["sys"]) == "35" and row["fam"] in p.FAMILIES]


class Source(unittest.TestCase):
    def test_vendored_tables_match_the_pins(self):
        self.assertEqual(source.commit(), "0942a8bc1e1a329801bba28310e2b0af211a3c1a")
        for rel in ("2das/feat.2da", "2das/skills.2da", "2das/classes.2da", "2das/spells.2da",
                    "tlk/prc8_consortium.tlk.xml", "include/prc_feat_const.nss",
                    "scripts/prc_feats.nss", "include/prc_inc_function.nss"):
            self.assertTrue(source.pinned(rel), rel)
            source.read_bytes(rel)  # raises if the bytes drifted

    def test_two_da_rows_and_names(self):
        feat = source.table("feat")
        self.assertEqual(feat[0]["LABEL"], "Alertness")
        self.assertIsNone(feat[0]["MINSTR"])
        self.assertEqual(index.feats()[0]["name"], "Alertness")  # base row: named by constant
        self.assertEqual(index.feats()[389]["name"], "Combat Expertise")  # NWN "Expertise"

    def test_include_constants_beat_the_stale_constant_column(self):
        # feat.2da row 5173 says FEAT_SMITE_UNDEAD; prc_feat_const.nss defines
        # FEAT_LEGENDARY_WRESTLER = 5173.
        self.assertEqual(source.table("feat")[5173]["Constant"], "FEAT_SMITE_UNDEAD")
        self.assertEqual(index.constants_of(5173), ["FEAT_LEGENDARY_WRESTLER"])

    def test_name_tiers(self):
        self.assertEqual(index.match("feat", "Great Cleave")[0], "exact")
        tier, rows = index.match("epic_feat", "Great Strength")
        self.assertEqual(tier, "epic family")
        self.assertGreater(len(rows), 1)
        self.assertEqual(index.match("feat", "No Such Feat Anywhere"), (None, []))


class Prerequisites(unittest.TestCase):
    def test_columns_become_checks(self):
        result = p._result("feat", "Great Cleave")
        self.assertEqual(result["prerequisites"],
                         {"abilities": {"str": 13}, "bab": 4, "feats": ["Power Attack", "Cleave"]})
        card = {"attributes": {"str": 14}, "bab": 4}
        checks = p.check_prerequisites(result["prerequisites"], card, ["Power Attack"])
        status = {c["requirement"]: c["status"] for c in checks}
        self.assertEqual(status, {"Str 13": "pass", "base attack bonus +4": "pass",
                                  "Power Attack": "pass", "Cleave": "fail"})

    def test_skill_ranks_are_purchased_ranks_only(self):
        prereq = {"skills": {"Tumble": 5}}
        self.assertEqual(p.check_prerequisites(prereq, {"skills": {"Tumble": 9}})[0]["status"],
                         "review")
        self.assertEqual(p.check_prerequisites(prereq, {"skill_ranks": {"Tumble": 5}})[0]["status"],
                         "pass")

    def test_unselectable_and_choice_families_are_marked(self):
        disarm = p.prerequisites(9)  # every minimum is 99: granted only
        self.assertEqual(disarm.get("selectable"), False)
        self.assertNotIn("abilities", disarm)
        fam = p.family_prerequisites(index.match("epic_feat", "Epic Toughness")[1])
        self.assertTrue(fam["epic"])
        self.assertIn("feats", fam["choice_dependent"])

    def test_every_matched_row_has_prerequisites_or_a_named_reason(self):
        for row in codex_rows():
            result = p._result(row["family"], row["name"])
            if result["status"] == "unmatched":
                continue
            with self.subTest(**row):
                self.assertTrue(result["prerequisites"] is not None or result.get("rows"))


class Idioms(unittest.TestCase):
    def test_statement_parser(self):
        stmts = nss.statements("int n = 2; if (GetHasFeat(FEAT_X, oPC)) { n += 1; } else n = 0;")
        self.assertEqual(stmts[0], ("simple", "int n = 2"))
        self.assertEqual(stmts[1][0], "if")
        self.assertEqual(stmts[1][2], [("simple", "n += 1")])
        self.assertEqual(stmts[1][3], [("simple", "n = 0")])
        self.assertEqual(nss.call("EffectACIncrease(2, AC_DODGE_BONUS)"),
                         ("EffectACIncrease", ["2", "AC_DODGE_BONUS"]))

    def test_effect_and_item_property_mappings(self):
        self.assertEqual(effects.effect_mods(
            "EffectLinkEffects(EffectACIncrease(2), EffectSavingThrowIncrease(SAVING_THROW_ALL, 1))",
            {}), [("ac", 2), ("fort", 1), ("ref", 1), ("will", 1)])
        self.assertEqual(effects.ip_mods(
            ["oSkin", '"t"', "4", "ITEM_PROPERTY_SAVING_THROW_BONUS_SPECIFIC",
             "IP_CONST_SAVEBASETYPE_WILL"], {}), [("will", 4)])
        self.assertEqual(effects.effect_mods("EffectDamageIncrease(DAMAGE_BONUS_2, "
                                             "DAMAGE_TYPE_SLASHING)", {}), [("bonus", 2)])
        # Skills map through skills.2da (_skill_ids.prc8).
        self.assertEqual(effects.effect_mods("EffectSkillIncrease(SKILL_HIDE, 2)", {}),
                         [("skill.hide", 2)])
        self.assertEqual(effects.effect_mods("EffectSkillDecrease(SKILL_ALL_SKILLS, 1)", {}),
                         [("skill.*", -1)])

    def test_unmapped_idioms_are_named(self):
        cases = {
            "EffectSkillIncrease(SKILL_LORE, 2)": "needs primitive: unknown skill Lore",
            "VersusAlignmentEffect(EffectACIncrease(2), ALIGNMENT_ALL, ALIGNMENT_EVIL)":
                "needs primitive: bonus only against an alignment",
            "EffectSavingThrowIncrease(SAVING_THROW_ALL, 4, SAVING_THROW_TYPE_FEAR)":
                "needs primitive: save bonus against a descriptor",
            "EffectDamageIncrease(DAMAGE_BONUS_1d6, DAMAGE_TYPE_FIRE)":
                "needs primitive: energy damage on every hit",
            "EffectACIncrease(GetAbilityModifier(ABILITY_WISDOM, oPC))":
                "needs primitive: ability-score modifier value",
        }
        for expr, tag in cases.items():
            with self.subTest(expr=expr):
                with self.assertRaises(effects.Gap) as ctx:
                    effects.effect_mods(expr, {})
                self.assertEqual(ctx.exception.tag, tag)

    def test_known_feats(self):
        rule, receipt = p.compile_feat("Epic Prowess", "epic_feat")
        self.assertEqual(rule["effects"], [dict(op="mod", stat="accuracy", value=1,
                                                group="prc8.epic_prowess.accuracy",
                                                until="encounter")])
        self.assertEqual(receipt["kind"], "modifier")
        rule, receipt = p.compile_feat("Power Attack")
        self.assertEqual(rule["toggle"]["declare"], "power_attack")
        # PRC Power Attack is a round-long mode capped at BAB (ft_poweratk.nss);
        # the engine already caps it, and per_swing_power_cap would grant
        # per-swing declarations the source does not have.
        card = p.opt_in(dict(bab=4), "Power Attack")
        self.assertEqual(card, dict(bab=4, audit_feats=["Power Attack"]))
        with self.assertRaises(p.Unsupported) as ctx:
            p.compile_feat("Legendary Wrestler", "epic_feat")
        self.assertEqual(ctx.exception.tag, "needs primitive: combat-maneuver check modifier")
        with self.assertRaises(p.Unsupported) as ctx:
            p.compile_feat("Great Strength", "epic_feat")
        self.assertEqual(ctx.exception.tag, "source: effect hard-coded in the NWN engine (no script)")


class Codex(unittest.TestCase):
    def test_every_row_converts_or_names_its_gap(self):
        converted = 0
        for row in codex_rows():
            with self.subTest(**row):
                result = p._result(row["family"], row["name"])
                self.assertIn(result["status"], ("converted", "unsupported", "unmatched"))
                if result["status"] == "converted":
                    converted += 1
                    if "effects" in result["rule"]:
                        p._validate(result["rule"])
                else:
                    self.assertTrue(result["tag"])
        self.assertGreaterEqual(converted, 4)

    def test_d35e_keeps_priority(self):
        self.assertFalse(p.codex_converted("35", "epic_feat", "Epic Level Handbook", "Epic Prowess"))
        self.assertTrue(p.codex_converted("35", "feat", "Complete_Warrior", "Epic Prowess"))
        self.assertTrue(p.codex_converted("35", "feat", "SRD 3.5", "Power Attack"))
        self.assertFalse(p.codex_converted("35", "spell", "SRD 3.5", "Fireball"))
        self.assertIsNone(p.codex_gap("35", "spell", "SRD 3.5", "Fireball"))
        self.assertEqual(p.codex_gap("35", "epic_feat", "Epic Level Handbook", "Legendary Wrestler"),
                         "needs primitive: combat-maneuver check modifier")


@__import__("functools").lru_cache(maxsize=1)
def all_rows():
    """{row: receipt or Unsupported} for every named PRC feat row."""
    out = {}
    for row in sorted(index.feats()):
        try:
            out[row] = p.compile_row(row)[1]
        except p.Unsupported as exc:
            out[row] = exc
    return out


def converted_entries():
    """Every distinct converted feat among the Codex rows, plus every other
    PRC feat row that converts (all of them: fewer than 30)."""
    seen, out = set(), []
    for row in codex_rows():
        result = p._result(row["family"], row["name"])
        if result["status"] == "converted" and result["receipt"]["row"] not in seen:
            seen.add(result["receipt"]["row"])
            out.append((row["family"], row["name"]))
    for row, receipt in all_rows().items():
        if isinstance(receipt, dict) and row not in seen:
            name = receipt["name"]
            if index.match("feat", name)[1][:1] == [row]:
                seen.add(row)
                out.append(("feat", name))
    return out


class AllRows(unittest.TestCase):
    def test_every_prc_feat_row_converts_or_names_its_gap(self):
        results = all_rows()
        self.assertGreater(len(results), 16000)
        for row, result in results.items():
            if isinstance(result, p.Unsupported):
                self.assertTrue(result.tag.startswith(("source: ", "needs primitive: ",
                                                       "needs idiom: ")), (row, result.tag))


@unittest.skipUnless(NATIVE, "Rust unavailable")
class KernelParity(unittest.TestCase):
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

    def fight(self, cards, seed):
        tmp = [ROOT / "tests" / f"_prc8_unit{k}.json" for k in range(2)]
        try:
            for card, path in zip(cards, tmp):
                path.write_text(json.dumps(card), encoding="utf8")
            reports = [characters.compile_files([path]) for path in tmp]
        finally:
            for path in tmp:
                path.unlink(missing_ok=True)
        for report in reports:
            self.assertTrue(report["ready"], report["errors"])
        state = r.start(
            copy.deepcopy(reports),
            [dict(id="Evoker", team="a", position=[0, 0, 0], speed=30, living=True,
                  dodge_override=dict(value=0, label="fixture: no Dodge")),
             dict(id="Hob", team="b", position=[5, 0, 0], speed=30, standard=["Longsword"])],
            seed, scoped=True,
        )
        state["order"] = [1, 0]
        for u in state["units"]:
            u["native"]["hp"] = 60
        return state

    def test_converted_feats_match_on_the_kernel(self):
        base = [json.loads((CONTROLS / n).read_text(encoding="utf8"))
                for n in ("evoker.json", "hobgoblin-warrior.json")]
        entries = converted_entries()
        self.assertGreaterEqual(len(entries), 4)  # 3 Codex feats + Dodge Bonus +4
        kinds = set()
        for family, name in entries:
            _, receipt = p.compile_feat(name, family)
            kinds.add(receipt["kind"])
            for seed in range(3):
                with self.subTest(feat=name, seed=seed):
                    if receipt["kind"] == "modifier":
                        cards = [p.opt_in(card, name, family=family) for card in base]
                        state = self.fight(cards, seed)
                        for u in state["units"]:
                            self.assertTrue(any(m["group"].startswith("prc8.") for m in u["mods"]))
                        self.same_turn(state, {})
                    else:
                        # Fixture attributes so the engine's SRD audit can
                        # certify the feat; the hobgoblin declares it.
                        hob = dict(copy.deepcopy(base[1]),
                                   attributes={"str": 13, "dex": 13, "con": 12, "int": 13,
                                               "wis": 10, "cha": 8})
                        # Combat Expertise is declared with a named melee
                        # attack action (abilities.py); mark the longsword.
                        hob["abilities"]["Longsword"]["melee_attack_action"] = True
                        cards = [base[0], p.opt_in(hob, name, family=family)]
                        state = self.fight(cards, seed)
                        declare = p.compile_feat(name, family)[0]["toggle"]["declare"]
                        log = self.same_turn(state, {declare: 1, "main": "Longsword"})
                        self.assertTrue(any(declare + "_declaration" in e for e in log["events"]),
                                        log["events"])
        self.assertEqual(kinds, {"modifier", "toggle"})


if __name__ == "__main__":
    unittest.main()
