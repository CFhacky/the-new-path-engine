import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts import abilities, kernel_bridge, roster, sheets
from scripts.gm_inspection_combat_bindings import (
    _replay, _revision, attest_combat_inputs, compare_combat_parity, inspect_ability_bindings, inspect_atlas_geometry,
    inspect_live_loadout,
)
from scripts.gm_table_evidence import evidence_digest


CONTEXT = {"universe": "demo", "lane": "bridge", "id": "frozen-bridge"}
ACTOR = "Iona"
CHECK = {"map_id": "bridge", "revision": "maps-v4", "frame": "survey-grid", "unit": "ft",
         "from": "gate", "to": "stairs"}


def request(**fields):
    return {"context": dict(CONTEXT), "sources": {}} | fields


def bind(packet, source, kind, record):
    packet["sources"][source] = {"kind": kind, "url": f"fixture:{source}", "locator": record.get("revision", source),
                                 "context": dict(CONTEXT), "sha256": evidence_digest(record)}
    return {"source": source, "record": record}


def reseal(packet, name):
    evidence = packet[name]
    packet["sources"][evidence["source"]]["sha256"] = evidence_digest(evidence["record"])


def ability_request():
    packet = request(actor=ACTOR, action={"trait": "refocus", "text": "refocus"}, bindings=None)
    packet["sheet"] = bind(packet, "sheet", "sheet", {
        "actor": ACTOR, "revision": "sheet-v3", "status": "ratified",
        "portable": {
            "name": ACTOR, "system": "35", "reviewed": True, "scope": "fixture mechanics",
            "hp": 10, "max_hp": 10, "ac": 10, "dr": 0, "defense": 0, "bab": 0, "initiative": 0,
            "abilities": {"Refocus": {"time": "main", "effects": [{"op": "heal", "value": 0}]}},
        },
        "traits": [{"id": "refocus", "name": "Refocus"}, {"id": "sense", "name": "Listen to echoes"}],
    })
    packet["bindings"] = bind(packet, "engine", "engine_manifest", {
        "revision": "binding-v4", "sheet_revision": "sheet-v3", "engine_revision": _revision(),
        "traits": {"refocus": {"engine_rule": "Refocus", "actions": {"refocus": {"kind": "main"}}}},
    })
    portable = packet["sheet"]["record"]["portable"]
    state = roster.start(
        [abilities.validate(sheets.compile_sheet(card)) for card in (portable, portable | {"name": "Guard"})],
        [{"id": ACTOR, "team": "A", "position": [0, 0, 0]},
         {"id": "Guard", "team": "B", "position": [5, 0, 0]}], 13, scoped=True,
    )
    state["order"] = [0, 1]
    packet["turn"] = bind(packet, "checkpoint", "checkpoint", {
        "actor": ACTOR, "revision": "turn-v7", "action": {"ability": "refocus", "action": "refocus"},
        "engine": {"state": state, "target": "Guard", "window": {"manual": True}, "lock": False, "moved": False},
        "budget": {"own_turn": True, "staggered": False, "suppressed": False, "turn_index": 1,
                   "windows": {"main": True, "move": True, "swift": True, "swift_debt": False, "reactions": 0},
                   "pools": {}, "limbs": {}},
    })
    return packet


def combat_request():
    packet = request(traces={})
    control = Path(__file__).resolve().parents[1] / "examples" / "characters" / "controls" / "hobgoblin-warrior.json"
    raw = json.loads(control.read_text())
    report = abilities.validate(sheets.compile_sheet(raw))
    state = roster.start(
        [report, copy.deepcopy(report)],
        [{"id": "H1", "team": "A", "position": [0, 0, 0]},
         {"id": "H2", "team": "B", "position": [5, 0, 0]}], 13, scoped=True,
    )
    _, first = roster.step(state, {})
    ruling = bind(packet, "rule", "ruling", {"revision": "strike-v2", "ruling": "Resolved as a single strike"})
    packet["ledger"] = bind(packet, "ledger", "combat_ledger", {
        "id": CONTEXT["id"], "revision": "ledger-v5", "state": state, "cursor": 0,
        "dice": first["dice"], "turns": [{"id": "turn-1", "plan": {}, "ruling": ruling}],
    })
    return packet


def atlas_request(operation):
    packet = request(check=CHECK | {"operation": operation})
    packet["atlas"] = bind(packet, "atlas", "atlas", {
        "id": "bridge", "revision": "maps-v4", "frame": "survey-grid", "unit": "ft",
        "positions": {"gate": [0, 0, 0], "stairs": [3, 4, 0]},
        "links": [{"id": "gate-arch", "from": "gate", "to": "arch", "distance": 4, "status": "open"},
                  {"id": "arch-stairs", "from": "arch", "to": "stairs", "distance": 6, "status": "open"}],
        "obstructions": {"complete": True,
                         "zones": [{"min": [1, 1, 0], "max": [2, 3, 2], "tags": ["opaque"]}]},
    })
    return packet


def loadout_request():
    packet = request(actor=ACTOR, render=True)
    packet["sheet"] = bind(packet, "sheet", "ratified_sheet", {
        "actor": ACTOR, "revision": "sheet-v3", "status": "ratified", "base": {"ac_35e": 15, "intrinsic_dr": 2},
    })
    greave = bind(packet, "greave-rule", "item_rule", {
        "item": "greave", "revision": "gear-v3", "status": "ratified",
        "effects": [{"system": "3.5e", "target": "ac", "type": "armor", "combine": "highest", "amount": 2},
                    {"system": "gurps", "target": "dr", "type": "armor", "combine": "highest", "amount": 3,
                     "regions": ["leg"]}],
    })
    packet["inventory"] = bind(packet, "inventory", "inventory", {
        "actor": ACTOR, "revision": "inventory-v8", "complete": True,
        "items": [{"id": "greave", "name": "<Greave>", "state": "present", "holder": ACTOR, "rules": greave}],
    })
    packet["loadout"] = bind(packet, "loadout", "loadout", {
        "actor": ACTOR, "revision": "loadout-v2", "complete": True,
        "items": [{"id": "greave", "state": "worn", "slot": "legs", "coverage": ["leg"]}],
    })
    fatigue = bind(packet, "fatigue-rule", "rule", {
        "condition": "fatigue", "revision": "conditions-v2", "status": "ratified",
        "effects": [{"system": "3.5e", "target": "ac", "type": "fatigue", "combine": "sum", "amount": -1}],
    })
    packet["conditions"] = bind(packet, "conditions", "conditions", {
        "actor": ACTOR, "revision": "conditions-v2", "complete": True,
        "items": [{"id": "fatigue", "kind": "condition", "state": "active", "rules": fatigue}],
    })
    return packet


class AbilityBindingTests(unittest.TestCase):
    def test_compile_and_pay_from_the_record_without_modifying_it(self):
        packet = ability_request()
        before = copy.deepcopy(packet)
        receipt = inspect_ability_bindings(packet)
        self.assertEqual("verified", receipt["status"], receipt)
        self.assertTrue(receipt["traits"][0]["executable"])
        self.assertTrue(receipt["traits"][0]["eligible"])
        self.assertFalse(receipt["traits"][1]["translated"])
        self.assertFalse(receipt["traits"][0]["eligibility"]["remaining"]["windows"]["main"])
        self.assertEqual(before, packet)

    def test_a_spent_window_blocks_and_stale_binding_holds(self):
        packet = ability_request()
        packet["turn"]["record"]["budget"]["windows"]["main"] = False
        reseal(packet, "turn")
        receipt = inspect_ability_bindings(packet)
        self.assertEqual("blocked", receipt["status"], receipt)
        packet["bindings"]["record"]["engine_revision"] = "older-engine"
        reseal(packet, "bindings")
        receipt = inspect_ability_bindings(packet)
        self.assertEqual("evidence_required", receipt["status"], receipt)
        self.assertIn("different engine revision", receipt["first_gap"])

    def test_tampered_sheet_cannot_supply_action_values(self):
        packet = ability_request()
        packet["sheet"]["record"]["portable"]["hp"] = 50
        receipt = inspect_ability_bindings(packet)
        self.assertEqual("invalid_request", receipt["status"], receipt)


    def test_budget_eligibility_alone_does_not_claim_engine_eligibility(self):
        packet = ability_request()
        del packet["turn"]["record"]["engine"]
        reseal(packet, "turn")
        receipt = inspect_ability_bindings(packet)
        self.assertEqual("evidence_required", receipt["status"], receipt)
        self.assertIsNone(receipt["traits"][0]["eligible"])
        self.assertTrue(receipt["traits"][0]["eligibility"]["budget_eligible"])

    def test_original_source_has_to_bind_the_entire_supplied_record(self):
        packet = ability_request()
        excerpts = {packet[key]["source"]: json.dumps(packet[key]["record"]) for key in ("sheet", "bindings", "turn")}
        turn_source = packet["turn"]["source"]
        excerpts[turn_source] = "record_sha256: " + packet["sources"][turn_source]["sha256"]
        self.assertEqual([], attest_combat_inputs("inspect_ability_bindings", packet, excerpts))
        excerpts["sheet"] = "The ratified original names Iona and Refocus."
        result = attest_combat_inputs("inspect_ability_bindings", packet, excerpts)
        self.assertEqual(["sheet"], [hold["source"] for hold in result])


class CombatParityTests(unittest.TestCase):
    def test_python_executes_without_the_rust_kernel_and_reports_the_hold(self):
        packet = combat_request()
        with patch.object(kernel_bridge, "executable", side_effect=kernel_bridge.KernelMissing("uninstalled")):
            receipt = compare_combat_parity(packet)
        self.assertEqual("evidence_required", receipt["status"], receipt)
        self.assertEqual("executed_with_retained_dice", receipt["engine_receipts"]["python"]["mode"])
        self.assertIn("unavailable", receipt["engine_holds"]["rust"])

    def test_sealed_captures_pin_common_dice_and_identify_first_changed_cost(self):
        packet = combat_request()
        ledger = packet["ledger"]["record"]
        python = _replay(ledger, roster.step)
        rust = copy.deepcopy(python)
        index = next(i for i, row in enumerate(rust[0]["events"]) if "cost" in row)
        rust[0]["events"][index]["cost"]["grit"] = 1
        for engine, rows in (("python", python), ("rust", rust)):
            packet["traces"][engine] = bind(packet, engine, "combat_trace", {
                "engine": engine, "revision": f"{engine}-v1", "ledger_sha256": evidence_digest(ledger), "turns": rows,
            })
        receipt = compare_combat_parity(packet)
        self.assertEqual("diverged", receipt["status"], receipt)
        self.assertEqual(["events", index, "cost", "grit"], receipt["first_divergence"]["path"])
        self.assertEqual("rule", receipt["first_divergence"]["ruling"]["id"])
        self.assertEqual("sealed_capture", receipt["engine_receipts"]["rust"]["mode"])
        packet["traces"]["rust"]["record"]["ledger_sha256"] = "0" * 64
        packet["sources"]["rust"]["sha256"] = evidence_digest(packet["traces"]["rust"]["record"])
        receipt = compare_combat_parity(packet)
        self.assertEqual("invalid_request", receipt["status"], receipt)

    def test_actual_native_kernel_matches_python_on_retained_dice(self):
        try:
            kernel_bridge.executable()
        except kernel_bridge.KernelMissing:
            self.skipTest("Installed native kernel required")
        packet = combat_request()
        before = copy.deepcopy(packet)
        receipt = compare_combat_parity(packet)
        self.assertEqual("matched", receipt["status"], receipt)
        self.assertGreater(receipt["retained_faces"], 0)
        self.assertEqual("executed_with_retained_dice", receipt["engine_receipts"]["rust"]["mode"])
        self.assertEqual(before, packet)
        self.assertEqual((0, 0, False), (receipt["writes"], receipt["rolls"], receipt["time_advanced"]))


class AtlasGeometryTests(unittest.TestCase):
    def test_travel_and_range_use_different_attested_values(self):
        packet = atlas_request("travel")
        packet["check"]["legs"] = ["gate-arch", "arch-stairs"]
        receipt = inspect_atlas_geometry(packet)
        self.assertEqual(10, receipt["distance"], receipt)
        packet["check"] = CHECK | {"operation": "range", "limit": 5}
        receipt = inspect_atlas_geometry(packet)
        self.assertEqual(25, receipt["distance_squared"], receipt)
        self.assertTrue(receipt["within_range"])
        packet["check"]["revision"] = "maps-v3"
        receipt = inspect_atlas_geometry(packet)
        self.assertEqual("evidence_required", receipt["status"], receipt)
        self.assertNotIn("distance_squared", receipt)

    def test_occlusion_is_geometric_and_observation_requires_its_own_record(self):
        packet = atlas_request("witness")
        receipt = inspect_atlas_geometry(packet)
        self.assertFalse(receipt["geometric_line_of_sight"])
        self.assertIsNone(receipt["observed"])
        witness = {"id": "sighting-2", **CHECK, "observed": True}
        packet["check"]["witness"] = bind(packet, "witness", "witness", witness)
        receipt = inspect_atlas_geometry(packet)
        self.assertEqual("conflict", receipt["status"], receipt)
        packet["atlas"]["record"]["obstructions"] = {"complete": False, "zones": []}
        reseal(packet, "atlas")
        receipt = inspect_atlas_geometry(packet)
        self.assertEqual("evidence_required", receipt["status"], receipt)
        self.assertNotIn("geometric_line_of_sight", receipt)


class LiveLoadoutTests(unittest.TestCase):
    def test_exact_inventory_placements_and_rules_drive_the_paper_doll(self):
        packet = loadout_request()
        receipt = inspect_live_loadout(packet)
        self.assertEqual("verified", receipt["status"], receipt)
        preview = receipt["paper_doll"]
        self.assertEqual({"legs": ["greave"]}, preview["occupied_slots"])
        self.assertEqual(16, preview["protection"]["ac_35e"])
        self.assertEqual({"leg": 5}, preview["protection"]["localized_dr"])
        self.assertEqual("greave-rule", receipt["item_source_bindings"]["greave"]["rules"]["id"])
        self.assertIn("&lt;Greave&gt;", receipt["html"])

    def test_cross_source_custody_conflict_never_enters_defense(self):
        packet = loadout_request()
        packet["inventory"]["record"]["items"][0]["holder"] = "guard"
        reseal(packet, "inventory")
        receipt = inspect_live_loadout(packet)
        self.assertEqual("evidence_required", receipt["status"], receipt)
        self.assertEqual("greave", receipt["conflicts"][0]["id"])
        self.assertEqual({}, receipt["paper_doll"]["occupied_slots"])
        self.assertIsNone(receipt["paper_doll"]["protection"]["ac_35e"])

    def test_incomplete_conditions_hold_the_totals(self):
        packet = loadout_request()
        packet["conditions"]["record"]["complete"] = False
        reseal(packet, "conditions")
        receipt = inspect_live_loadout(packet)
        self.assertEqual("evidence_required", receipt["status"], receipt)
        self.assertEqual(15, receipt["paper_doll"]["protection"]["base_ac_35e"])
        self.assertIsNone(receipt["paper_doll"]["protection"]["ac_35e"])


if __name__ == "__main__":
    unittest.main()
