"""Every grant on Arik's dated level-20 sheet is accounted for (Phase 4 gate).

``migration/arik_grants.json`` lists each mechanical entry of the dated sheet
by name, with no sheet text, and says where it lives in the compiled pit card:
- a compiled rule, a resource pool, a form, a carried item or a feat check;
- a supplied total or card field;
- outside the encounter scope, with a fixed reason;
- open authority, with what is missing.

This test checks every target against the compiled measured and bound cards,
and every compiled rule, pool, form and item against the ledger. Each rule
target must have its legal and rejected live cases in
``test_arik_abilities_live``. ``migration/ARIK_GRANTS.md`` is rendered from the
ledger by ``scripts/grant_ledger.py``.
"""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples/characters"), str(ROOT / "tests")]
import grant_ledger, pit  # noqa: E402
import test_arik_abilities_live as live  # noqa: E402

LEDGER = json.loads((ROOT / "migration" / "arik_grants.json").read_text(encoding="utf8"))
GRANTS = LEDGER["grants"]
CARDS = [pit.prepare(mode, "default")[0] for mode in ("measured", "bound")]


def union(get):
    out = set()
    for c in CARDS:
        out |= set(get(c))
    return out


RULES = union(lambda c: c["rules"])
POOLS = union(lambda c: c["card"]["pools"])
FORMS = union(lambda c: c["card"]["forms"])
ITEMS = union(lambda c: c["card"]["inventory"])
FEATS = union(lambda c: [x["name"] for x in c.get("feat_checks", [])])
FIELDS = union(lambda c: c["card"])


class Ledger(unittest.TestCase):
    def test_entries_are_well_formed(self):
        names = [g["name"] for g in GRANTS]
        self.assertEqual(len(names), len(set(names)))
        for g in GRANTS:
            self.assertIn(g["status"], grant_ledger.STATUSES, g)
            if g["status"] == "out":
                self.assertIn(g["reason"], grant_ledger.REASONS.values(), g)
            elif g["status"] == "open":
                self.assertTrue(g["reason"].strip(), g)
            else:
                self.assertIn("target", g, g)

    def test_every_target_exists_on_the_compiled_card(self):
        where = dict(pool=POOLS, form=FORMS, item=ITEMS, feat=FEATS, total=FIELDS, card=FIELDS)
        for g in GRANTS:
            if g["status"] == "rule":
                for name in g["target"]:
                    self.assertIn(name, RULES, g["name"])
            elif g["status"] in where:
                self.assertIn(g["target"], where[g["status"]], g["name"])

    def test_every_compiled_rule_pool_form_and_item_is_sourced(self):
        cited = {s: set() for s in ("rule", "pool", "form", "item", "feat")}
        for g in GRANTS:
            if g["status"] == "rule":
                cited["rule"] |= set(g["target"])
            elif g["status"] in cited:
                cited[g["status"]].add(g["target"])
        # A pool or form is sourced through a cited rule that spends it or is
        # restricted to it.
        rules = {}
        for c in CARDS:
            rules.update(c["rules"])
        for name in cited["rule"]:
            cited["pool"] |= set(grant_ledger.spends(rules[name]))
            cited["form"] |= set(rules[name].get("forms", []))
        self.assertEqual(sorted(RULES - cited["rule"]), [])
        self.assertEqual(sorted(POOLS - cited["pool"]), [])
        self.assertEqual(sorted(FORMS - cited["form"]), [])
        self.assertEqual(sorted(ITEMS - cited["item"]), [])
        self.assertEqual(sorted(FEATS - cited["feat"]), [])

    def test_rule_targets_have_live_legal_and_rejected_cases(self):
        for g in GRANTS:
            for name in g.get("target", []) if g["status"] == "rule" else []:
                self.assertIn(name, live.REGISTRY, g["name"])

    def test_generated_table_is_current(self):
        path = ROOT / "migration" / "ARIK_GRANTS.md"
        self.assertEqual(path.read_text(encoding="utf8"), grant_ledger.render(LEDGER))


if __name__ == "__main__":
    unittest.main()
