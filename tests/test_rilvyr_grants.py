"""Every entry of Rilvyr's committed sources is accounted for (Phase 4 gate).

``migration/rilvyr_grants.json`` lists, by name, every ability, maneuver,
class feature, feat, native attribute, advantage, skill, disadvantage,
purchase, skill rank and loadout item in his committed sources. Each says
where it lives on his compiled card, why it is outside the encounter scope,
or what authority is missing. The private December pit dossier those files
reconstruct is not in the repository, so it cannot be checked here.

The test checks that:
- every source entry appears in the ledger;
- every target exists on his cards across all modes and preparations and in
  the weapon-disarm fixture;
- every compiled rule, pool, form and feat check is cited;
- every cited rule has its live legal and rejected cases in
  ``test_rilvyr_rules_live``.
"""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples/characters"), str(ROOT / "tests")]
import grant_ledger  # noqa: E402
import test_rilvyr_rules_live as live  # noqa: E402

EX = ROOT / "examples" / "characters"
LEDGER = json.loads((ROOT / "migration" / "rilvyr_grants.json").read_text(encoding="utf8"))
GRANTS = LEDGER["grants"]
NAMES = {g["name"] for g in GRANTS}
RIL = 1


def cards():
    out = [live.cards("disarm")[RIL]]
    for mode in live.MODES:
        out += [live.cards(mode, school)[RIL] for school in ("P-WFGS", "D-WFGI", "P-WGMQ", "P-WGSM")]
    return out


CARDS = cards()
RULES = {}
for _c in CARDS:
    RULES.update(_c["rules"])
POOLS = set().union(*[c["card"].get("pools", {}) for c in CARDS])
FORMS = set().union(*[c["card"].get("forms", {}) for c in CARDS])
FEATS = set().union(*[[x["name"] for x in c.get("feat_checks", [])] for c in CARDS])
FIELDS = set().union(*[c["card"] for c in CARDS])


def read(name):
    return json.loads((EX / name).read_text(encoding="utf-8-sig"))


class Ledger(unittest.TestCase):
    def test_every_source_entry_is_listed(self):
        sheet, native = read("rilvyr.json"), read("rilvyr-native.json")
        expected = set(sheet["abilities"])
        expected |= {step["learn"] for step in read("rilvyr-training.json")}
        for group in native["cp_ledger"].values():
            expected |= set(group)
        expected |= {name + " ranks" for name in sheet["skill_ranks"]}
        expected |= {x["name"] for x in CARDS[0].get("fighter_checks", [])}
        expected |= set(CARDS[0]["card"]["warblade_features"])
        self.assertEqual(sorted(expected - NAMES), [])
        feats = {g["target"] for g in GRANTS if g["status"] == "feat"}
        self.assertEqual(sorted(set(CARDS[0]["card"]["audit_feats"]) - feats), [])

    def test_entries_are_well_formed(self):
        self.assertEqual(len(GRANTS), len(NAMES))
        for g in GRANTS:
            self.assertIn(g["status"], grant_ledger.STATUSES, g)
            if g["status"] == "out":
                self.assertIn(g["reason"], grant_ledger.REASONS.values(), g)
            elif g["status"] == "open":
                self.assertTrue(g["reason"].strip(), g)

    def test_every_target_exists_on_the_compiled_cards(self):
        where = dict(pool=POOLS, form=FORMS, feat=FEATS, total=FIELDS, card=FIELDS)
        for g in GRANTS:
            for name in (g["target"] if g["status"] == "rule" else []) + g.get("rules", []):
                self.assertIn(name, RULES, g["name"])
            if g["status"] in where:
                self.assertIn(g["target"], where[g["status"]], g["name"])

    def test_every_compiled_rule_pool_form_and_feat_is_cited(self):
        rules, pools, forms, feats = set(), set(), set(), set()
        for g in GRANTS:
            rules |= set(g["target"] if g["status"] == "rule" else []) | set(g.get("rules", []))
            if g["status"] == "pool":
                pools.add(g["target"])
            if g["status"] == "form":
                forms.add(g["target"])
            if g["status"] == "feat":
                feats.add(g["target"])
        for name in rules:
            pools |= set(grant_ledger.spends(RULES[name]))
            forms |= set(RULES[name].get("forms", []))
        self.assertEqual(sorted(set(RULES) - rules), [])
        self.assertEqual(sorted(POOLS - pools), [])
        self.assertEqual(sorted(FORMS - forms), [])
        self.assertEqual(sorted(FEATS - feats), [])
        self.assertLessEqual(rules, set(live.REGISTRY))

    def test_generated_table_is_current(self):
        path = ROOT / "migration" / "RILVYR_GRANTS.md"
        self.assertEqual(path.read_text(encoding="utf8"), grant_ledger.render(LEDGER))


if __name__ == "__main__":
    unittest.main()
