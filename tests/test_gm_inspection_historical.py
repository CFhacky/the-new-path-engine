import copy
import unittest
from uuid import UUID

from scripts.gm_inspection_historical import inspect_historical_state, inspect_s076_historical_state
from scripts.gm_table_evidence import evidence_digest


CONTEXT = {"universe": "Test world", "lane": "A", "id": "T04"}
HISTORICAL_ROLES = ("sheet", "lane_router", "resume_card", "recovered_close")
PAGES = {role: "https://app.notion.com/p/" + UUID(int=index + 1).hex
         for index, role in enumerate(HISTORICAL_ROLES)}
EXCERPTS = {
    "sheet": (
        "## 1. At the table\n\n"
        "<b>Level 18, for sessions dated before the Span</b> (ruling), the Hell Day 7, Hammer 1495 "
        "main lane included: 161,250 XP, Monk 8. Historical values: HP 123, BAB +14, Tempest +24, "
        "Stunning Fist 10, ki 8, AC 30, Will +10. This is a fixture.\n\n"
        "Level 20 for later play: 199,000 XP, Monk 12, HP 220, BAB +18."
    ),
    "lane_router": "## The Lanes\n| <b>Arik</b> (Surface empire) | S076, Hell Day 7, level 18, 161,250 XP (R1). |",
    "resume_card": "<b>EXACT LIVE FREEZE:</b> the team is inbound to Skyreach and has not landed in played text.",
    "recovered_close": (
        "## 2. Treasury and item state\n\n- Arik received the twin seal-stone.\n\n"
        "## 11. Exact next opening state\n\n<b>Day 7 Hammer 1495 DR, midday Hell-cycle.</b>\n\n"
        "- Arik is at Skyreach.\n- The team is inbound and has not yet landed in played text.\n"
        "- No debrief has occurred."
    ),
}


def record(identifier, fields, **changes):
    return {"id": identifier, "source": identifier, "actor": "Mara", "at": 8, "clock": "Watch",
            "version": "pinned-1", "status": "accepted", "fields": fields, **changes}


def packet(records, wanted=None):
    kinds = {"sheet": "sheet", "loadout": "played_record", "abilities": "played_record", "rulings": "ruling"}
    return {"context": dict(CONTEXT), "actor": "Mara", "at": 8, "clock": "Watch", "records": records,
            "sources": {item["source"]: {"kind": kinds[next(iter(item["fields"]))], "url": "fixture://test/state",
                                       "locator": item["id"], "context": dict(CONTEXT),
                                       "sha256": evidence_digest(item)} for item in records},
            "required_fields": wanted or {"sheet": ["dexterity"]}}


def notion_readbacks(compact=True):
    if compact:
        return {role: {"url": PAGES[role], "title": role, "text": content, "complete_section": True}
                for role, content in EXCERPTS.items()}
    return {role: {"id": str(UUID(PAGES[role].rsplit("/", 1)[1])),
                   "text": f'<page url="{PAGES[role]}">\n<content>\n{content}\n</content>\n</page>'}
            for role, content in EXCERPTS.items()}


class HistoricalInspectionTests(unittest.TestCase):
    def test_reconstructs_only_fields_supported_at_requested_checkpoint(self):
        request = packet([
            record("historical-sheet", {"sheet": {"dexterity": 14}}, at=6, through=8),
            record("accepted-loadout", {"loadout": {"shield": {"holder": "Mara", "state": "equipped"}}}),
            record("late-level", {"sheet": {"dexterity": 18}}, at=9),
            record("early-unpinned-time", {"sheet": {"strength": 17}}, at=7),
            record("draft", {"abilities": {"Vault": "trained"}}, status="proposed"),
            record("wrong-clock", {"sheet": {"hit_points": 30}}, clock="Surface"),
        ], {"sheet": ["dexterity", "strength"], "loadout": ["shield"], "abilities": ["Vault"]})
        out = inspect_historical_state(request)
        self.assertEqual(out["status"], "partial")
        self.assertEqual(out["state"]["sheet"]["dexterity"]["value"], 14)
        self.assertEqual(out["state"]["sheet"]["strength"], {"status": "unknown"})
        self.assertEqual(out["state"]["loadout"]["shield"]["value"]["state"], "equipped")
        self.assertEqual(out["state"]["abilities"]["Vault"], {"status": "unknown"})
        self.assertEqual([row["reason"] for row in out["excluded_records"]],
                         ["after_checkpoint", "coverage_ended", "unconfirmed_record", "different_actor_or_clock"])
        self.assertEqual((out["writes"], out["rolls"], out["time_advanced"], out["played"]), (0, 0, False, False))

    def test_cannot_relabel_a_profile_as_played_equipment(self):
        request = packet([record("sheet", {"loadout": {"shield": "worn"}})])
        request["sources"]["sheet"]["kind"] = "sheet"
        out = inspect_historical_state(request)
        self.assertEqual(out["status"], "invalid_request")
        self.assertIn("Source type", out["reason"])

    def test_failed_receipt_digest_and_wrong_lane_are_rejected(self):
        request = packet([record("sheet", {"sheet": {"dexterity": 14}})])
        mutated = copy.deepcopy(request)
        mutated["records"][0]["fields"]["sheet"]["dexterity"] = 18
        self.assertIn("pinned receipt", inspect_historical_state(mutated)["reason"])
        request["sources"]["sheet"]["context"]["lane"] = "B"
        self.assertIn("checkpoint", inspect_historical_state(request)["reason"])

    def test_overlapping_claims_require_supersession(self):
        first = record("first", {"sheet": {"dexterity": 14, "strength": 11}})
        second = record("second", {"sheet": {"dexterity": 12}})
        out = inspect_historical_state(packet([first, second]))
        self.assertEqual(out["status"], "conflict")
        self.assertEqual({row["value"] for row in out["state"]["sheet"]["dexterity"]["candidates"]}, {12, 14})
        corrected = second | {"supersedes": ["first"]}
        out = inspect_historical_state(packet([first, corrected]))
        self.assertEqual(out["status"], "reconstructed")
        self.assertEqual(out["state"]["sheet"]["dexterity"]["value"], 12)
        self.assertEqual(out["state"]["sheet"]["strength"]["value"], 11)
        self.assertEqual(out["state"]["sheet"]["dexterity"]["proof"][0]["record"], "second")

    def test_cyclic_supersession_is_not_a_projection(self):
        first = record("first", {"sheet": {"dexterity": 14}}, supersedes=["second"])
        second = record("second", {"sheet": {"dexterity": 12}}, supersedes=["first"])
        self.assertIn("cycle", inspect_historical_state(packet([first, second]))["reason"])

    def test_s076_original_and_excerpt_readbacks_match(self):
        complete = inspect_s076_historical_state(notion_readbacks(False), PAGES)
        short = inspect_s076_historical_state(notion_readbacks(), PAGES)
        self.assertEqual(complete, short)
        self.assertEqual(short["status"], "partial")
        self.assertEqual(short["state"]["sheet"]["xp"]["value"], 161250)
        self.assertEqual(short["state"]["sheet"]["bab"]["value"], 14)
        self.assertEqual(short["state"]["sheet"]["hp_current"], {"status": "unknown"})
        self.assertEqual(short["state"]["loadout"]["twin_seal_stone_received"]["value"], True)
        self.assertEqual(short["state"]["abilities"]["complete_repertoire"], {"status": "unknown"})
        self.assertEqual((short["writes"], short["rolls"], short["time_advanced"], short["played"]), (0, 0, False, False))

    def test_s076_refuses_mismatched_sources_and_advancement(self):
        readbacks = notion_readbacks()
        readbacks["sheet"]["url"] = PAGES["lane_router"]
        self.assertEqual(inspect_s076_historical_state(readbacks, PAGES)["status"], "source_required")
        readbacks = notion_readbacks()
        readbacks["lane_router"]["text"] = readbacks["lane_router"]["text"].replace("161,250", "181,250")
        self.assertIn("disagree", inspect_s076_historical_state(readbacks, PAGES)["reason"])
        readbacks = notion_readbacks()
        readbacks["recovered_close"]["text"] = readbacks["recovered_close"]["text"].replace("No debrief has occurred.", "Debrief concluded.")
        self.assertIn("held debrief", inspect_s076_historical_state(readbacks, PAGES)["reason"])
