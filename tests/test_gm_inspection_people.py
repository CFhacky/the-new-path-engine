"""Identity, staffing, and disclosure receipts for the read-only GM route."""

from copy import deepcopy
import json
import unittest

from scripts.gm_inspection_people import (
    S076_DORN_NPC_PAGE, attest_people_inputs, build_redacted_player_recap, inspect_npc_identity,
    inspect_npc_substitutions, replay_npc_belief_corrections, resolve_s076_dorn_identity,
    s076_dorn_identity_source,
)
from scripts.gm_table_evidence import evidence_digest
from scripts.gm_workflow_sources import PAGES, _page_key


CONTEXT = {"universe": "example", "lane": "North River", "id": "ferry-watch"}
EARLIER = CONTEXT | {"id": "ferry-dawn"}
OTHER = CONTEXT | {"lane": "South River"}
PAGE_ONE = "1" * 32
PAGE_TWO = "2" * 32
CLOCK = "ferry-clock"


def source(key, context=CONTEXT):
    return {"kind": "fixture", "url": f"fixture:{key}", "locator": key, "context": context}


def scope(*keys):
    return {"context": CONTEXT, "sources": {key: source(key) for key in keys}, "clock": CLOCK, "at": 20}


def record(key, **values):
    return {"clock": CLOCK, "source": key, **values}


def packet(identity, recipient, fact, at, *, read=True, speaker="Nell"):
    def event(kind, tick, actor, **values):
        return record(identity, id=f"{identity}-{kind}", kind=kind, at=tick, actor=actor, **values)

    return {"dispatch": {"id": identity, "sender": speaker, "recipient": recipient,
                         "sealed": True, "source": identity, "content": fact}, "events": [
        event("dispatched", at - 4, speaker), event("custody", at - 3, speaker, to=recipient),
        event("received", at - 2, recipient), event("opened", at - 1, recipient),
        *([event("read", at, recipient)] if read else []),
    ]}


class PeopleInspections(unittest.TestCase):
    def assert_read_only(self, result):
        self.assertEqual({key: result[key] for key in ("writes", "rolls", "time_advanced", "played", "writes_authorized")},
                         {"writes": 0, "rolls": 0, "time_advanced": False, "played": False, "writes_authorized": False})
        self.assertEqual(result["receipt_sha256"], evidence_digest({key: value for key, value in result.items()
                                                                    if key != "receipt_sha256"}))

    def test_alias_resolution_requires_complete_lane_and_exact_links(self):
        row = {"canonical_page_id": PAGE_ONE, "name": "Nell Voss", "aliases": ["Nell"], "source": "npc",
               "roster_id": "crew-1", "roster_source": "roster", "context": CONTEXT}
        data = {"query": "Nell", "context": CONTEXT, "sources": {key: source(key) for key in ("npc", "roster", "coverage")},
                "records": [row, row | {"canonical_page_id": PAGE_TWO, "context": OTHER, "source": "unopened"}]}
        self.assertEqual(inspect_npc_identity(data)["status"], "needs_evidence")
        exact = inspect_npc_identity(data | {"query": PAGE_ONE})
        self.assertEqual(exact["status"], "resolved")
        covered = data | {"coverage": {"source": "coverage", "complete": True, "page_ids": [PAGE_ONE]}}
        answer = inspect_npc_identity(covered)
        self.assertEqual(answer["status"], "resolved")
        self.assertEqual(answer["missing_bindings"], ["nemesis_save_id"])
        self.assertEqual(answer["identity"]["links"]["roster_id"]["id"], "crew-1")
        self.assertNotIn(PAGE_TWO, str(answer))
        self.assert_read_only(answer)

    def test_alias_collision_and_stable_id_collision_are_distinct(self):
        row = {"canonical_page_id": PAGE_ONE, "name": "Nell Voss", "aliases": ["Nell"], "source": "npc",
               "roster_id": "crew-1", "roster_source": "roster", "context": CONTEXT}
        data = {"query": "Nell", "context": CONTEXT, "sources": {key: source(key) for key in ("npc", "roster", "other")},
                "records": [row, row | {"canonical_page_id": PAGE_TWO, "name": "Nell Sael", "source": "other"}]}
        self.assertEqual(inspect_npc_identity(data)["status"], "ambiguous")
        conflict = inspect_npc_identity(data | {"query": PAGE_ONE})
        self.assertEqual(conflict["status"], "conflicting_bindings")
        self.assertEqual(conflict["conflicts"], ["roster_id"])

    def test_nemesis_binding_is_specific_to_one_save(self):
        row = {"canonical_page_id": PAGE_ONE, "name": "Nell Voss", "aliases": [], "source": "npc",
               "nemesis_save_id": "desk-nell", "nemesis_campaign_id": "ferry", "nemesis_source": "save",
               "context": CONTEXT}
        data = {"query": PAGE_ONE, "context": CONTEXT,
                "sources": {key: source(key) for key in ("npc", "other", "save", "coverage")},
                "records": [row, row | {"canonical_page_id": PAGE_TWO, "name": "Nell Sael", "source": "other",
                                        "nemesis_campaign_id": "hills"}],
                "coverage": {"source": "coverage", "page_ids": [PAGE_ONE, PAGE_TWO], "complete": True}}
        exact = inspect_npc_identity(data | {"query": "ferry:desk-nell"})
        self.assertEqual(exact["status"], "resolved")
        self.assertEqual(exact["identity"]["links"]["nemesis_save_id"]["campaign_id"], "ferry")
        self.assertEqual(inspect_npc_identity(data | {"query": "desk-nell"})["status"], "ambiguous")

    def test_natural_s076_identity_only_uses_the_governed_participant(self):
        context = {"universe": "Universe 2", "lane": "Arik–Hell", "id": "S076"}
        request = "Which Dorn is named at S076 in Arik Hell?"
        close_url = "https://app.notion.com/p/" + PAGE_TWO
        title = "ARIK SESSION S076 — RECOVERED CANON CLOSE"
        pages = {close_url: {"title": title, "text": "## Recorded Orders\n\n### Dorn Il-Khan\n\nThe earlier passage was played."}}
        authority = {"complete": True, "reads": [{"role": "snapshot_authority_2", "url": close_url,
                      "complete": True, "sha256": "d" * 64}],
                     "destinations": [{"role": "npc_register", "url": PAGES["npc_register"]}]}
        self.assertEqual(s076_dorn_identity_source(context, request, authority, pages), S076_DORN_NPC_PAGE)
        self.assertIsNone(s076_dorn_identity_source(context, "Which Dorn Ironlock at S076?", authority, pages))
        self.assertIsNone(s076_dorn_identity_source(context | {"id": "S075"}, request, authority, pages))
        self.assertIsNone(s076_dorn_identity_source(context, request, authority | {"complete": False}, pages))
        self.assertEqual(resolve_s076_dorn_identity(context, request, authority, pages)["status"], "needs_evidence")
        pages[S076_DORN_NPC_PAGE] = {"title": "Dorn Il-Khan, the Unbound", "complete": True,
                                   "ancestor_page_ids": [_page_key(PAGES["npc_register"])],
                                   "native_properties": json.dumps({"Name": "Dorn Il-Khan, the Unbound",
                                      "Aliases": "The Unbound; The Butcher of Barrow", "url": S076_DORN_NPC_PAGE})}
        answer = resolve_s076_dorn_identity(context, request, authority, pages)
        self.assertEqual(answer["status"], "resolved")
        self.assertEqual(answer["identity"]["aliases"], ["The Butcher of Barrow", "The Unbound"])
        self.assertEqual(answer["lane_binding"]["locator"], "### Dorn Il-Khan")
        self.assertEqual(answer["missing_bindings"], ["roster_id", "nemesis_save_id"])
        self.assert_read_only(answer)
        pages[S076_DORN_NPC_PAGE]["ancestor_page_ids"] = [PAGE_ONE]
        self.assertEqual(resolve_s076_dorn_identity(context, request, authority, pages)["status"], "needs_evidence")

    def test_unrelated_exact_excerpt_is_not_an_identity_or_disclosure_binding(self):
        identity = {"context": CONTEXT, "records": [{"canonical_page_id": PAGE_ONE, "name": "Nell Voss",
                    "aliases": ["Quartermaster"], "source": "npc", "context": CONTEXT}]}
        self.assertEqual(attest_people_inputs("inspect_npc_identity", identity, {"npc": "Old mention of Nell Voss"}),
                         [{"source_id": "npc", "binding": "canonical NPC name and aliases"}])
        self.assertEqual(attest_people_inputs("inspect_npc_identity", identity,
                                             {"npc": "Name: Nell Voss. Aliases: Quartermaster."}), [])
        recap = {"context": CONTEXT, "actor": "Rin", "at": 20, "entries": [
            {"id": "event-11", "context": CONTEXT, "source": "canon", "fact": "the ferryman hid a key", "at": 12,
             "visibility": "player", "played": True, "knowledge_id": "report-31"}], "evidence": [
             {"id": "report-31", "context": CONTEXT, "source": "witness", "actor": "Rin", "acquired_at": 12,
              "basis": "report", "informant": "Nell", "fact": "the ferryman hid a key"}]}
        excerpts = {"canon": "event-11 confirmed played event: the ferryman hid a key",
                    "witness": "report-31: Nell considered whether Rin should know the ferryman hid a key"}
        self.assertEqual(attest_people_inputs("build_redacted_player_recap", recap, excerpts),
                         [{"source_id": "witness", "binding": "actual player acquisition"}])

    def test_substitution_requires_availability_decision_and_office(self):
        data = scope("crew", "duty", "schedule", "decision", "mandate")
        data["crew"] = {"request": {"location": "landing", "start": 21, "end": 24, "minimum": 1, "role": "helm"},
                        "coverage": record("schedule", start=20, through=24),
                        "members": [record("crew", id=actor, unit="watch", roles=["helm"],
                                           location="landing", ready_at=19) for actor in ("Nell", "Cael", "Rin")],
                        "commitments": [record("duty", id="post", member="Cael", location="landing", start=22, end=24)],
                        "travel": []}
        move = {"move": "helm relief", "priority": 1, "cost": "a watch", "abandon_if": "a prior duty overlaps",
                "basis": "recorded experience", "source": "decision", "requires": {"ready": True}}
        data["candidates"] = [{"id": actor, "move": "helm relief", "office_required": actor in {"Nell", "Rin"},
                               "profile": {"constraints": {}, "moves": [move]},
                               "facts": {"ready": {"value": True, "status": "confirmed", "source": "decision"}}}
                              for actor in ("Nell", "Cael", "Rin")]
        data["candidates"][0]["mandate"] = {"office": "watch chief", "actor": "Nell", "action": "helm relief",
            "target": "landing", "rule": {"source": "mandate", "appointment_steps": [], "powers": [
                {"action": "helm relief", "targets": ["landing"], "steps": [], "delegable": False}]},
            "events": [], "initial": {"actor": "Nell", "at": 4, "source": "mandate"}}
        result = inspect_npc_substitutions(data)
        self.assertEqual(result["status"], "needs_evidence")
        self.assertEqual(result["viable"], ["Nell"])
        self.assertEqual([row["status"] for row in result["findings"]], ["viable", "blocked", "needs_evidence"])
        self.assertEqual(result["findings"][0]["mandate"]["status"], "authorized")
        self.assert_read_only(result)
        data["crew"].pop("coverage")
        self.assertEqual(inspect_npc_substitutions(data)["viable"], [])

    def test_recap_withholds_gm_only_other_actor_and_unread_report(self):
        data = scope("canon", "observation", "rumor", "correction")
        data["sources"]["observation"] = source("observation", EARLIER)
        data["actor"] = "Rin"
        facts = [("observed", "the ferry lantern is lit", "Rin", "firsthand", "observation", 6),
                 ("secret", "the lockbox is false", "Rin", "gm_only", "observation", 6),
                 ("other", "the courier hid the key", "Cael", "firsthand", "observation", 6),
                 ("report", "the rope is frayed", "Rin", "report", "rumor", 10),
                 ("unread", "a spare rope is aboard", "Rin", "report", "correction", 17)]
        data["evidence"] = [{"id": identity, "context": EARLIER if key == "observation" else CONTEXT,
                             "source": key, "acquired_at": tick, "actor": actor, "topic": identity,
                             "basis": basis, "fact": fact} | ({"informant": "Nell"} if basis == "report" else {})
                            for identity, fact, actor, basis, key, tick in facts]
        data["entries"] = [{"id": "event-" + identity, "context": CONTEXT, "source": "canon", "played": True,
                            "at": 5, "visibility": "gm_only" if identity == "secret" else "player",
                            "fact": fact, "knowledge_id": identity} | ({"dispatch_id": key} if basis == "report" else {})
                           for identity, fact, _, basis, key, _ in facts]
        data["dispatches"] = [packet("rumor", "Rin", "the rope is frayed", 10),
                              packet("correction", "Rin", "a spare rope is aboard", 17, read=False)]
        result = build_redacted_player_recap(data)
        self.assertEqual(result["player"], {"actor": "Rin", "recap": "Rin observed the ferry lantern is lit.\n"
                                                                    "Nell told Rin that the rope is frayed."})
        self.assertEqual({row["reason"] for row in result["private_receipt"]["withheld"]},
                         {"gm_only", "no_matching_player_acquisition", "missing_matching_read_receipt"})
        self.assertNotIn("lockbox", str(result))
        self.assertNotIn("spare rope", str(result))
        self.assert_read_only(result)

    def test_belief_replay_separates_received_read_and_adopted(self):
        data = scope("rumor-rin", "rumor-cael", "correction-rin", "correction-cael", "claim-rumor", "claim-correction", "belief")
        first, corrected = "the east landing is closed", "the east landing is open"
        data.update(actors=["Rin", "Cael"], topic="landing status", dispatches=[
            packet("rumor-rin", "Rin", first, 6), packet("rumor-cael", "Cael", first, 7),
            packet("correction-rin", "Rin", corrected, 13), packet("correction-cael", "Cael", corrected, 14, read=False)],
            claims=[{"id": "r", "topic": "landing status", "kind": "rumor", "fact": first,
                     "speaker": "Nell", "source": "claim-rumor", "dispatch_ids": ["rumor-rin", "rumor-cael"]},
                    {"id": "c", "topic": "landing status", "kind": "correction", "fact": corrected, "replaces": "r",
                     "speaker": "Nell", "source": "claim-correction", "dispatch_ids": ["correction-rin", "correction-cael"]}],
            beliefs=[{"id": "rin-original", "actor": "Rin", "claim_id": "r", "at": 8, "source": "belief"},
                     {"id": "cael-original", "actor": "Cael", "claim_id": "r", "at": 9, "source": "belief"}])
        result = replay_npc_belief_corrections(data)
        rin, cael = result["findings"]
        self.assertEqual(rin["heard_claim_ids"], ["r", "c"])
        self.assertEqual(rin["corrections"], [{"claim_id": "c", "replaces": "r", "status": "correction_heard"}])
        self.assertEqual(rin["belief_status"], "last_recorded_unchanged")
        self.assertEqual(cael["heard_claim_ids"], ["r"])
        self.assertEqual(cael["held"], [{"claim_id": "c", "reason": "no_recorded_read"}])
        self.assertNotIn(corrected, str(cael))
        adopted = deepcopy(data)
        adopted["beliefs"].append({"id": "rin-adopted", "actor": "Rin", "claim_id": "c", "at": 15, "source": "belief"})
        self.assertEqual(replay_npc_belief_corrections(adopted)["findings"][0]["belief_status"], "changed")
        adopted["beliefs"][-1]["actor"] = "Cael"
        self.assertEqual(replay_npc_belief_corrections(adopted)["status"], "invalid_request")
        self.assert_read_only(result)
