"""Tests for the 4-panel AI DM Screen and verified book-RAW lookup tables."""

from __future__ import annotations

import asyncio
from contextlib import closing
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import (  # noqa: E402
    abilities,
    gm_campaign_inspections,
    gm_dm_screen,
    gm_scene,
    gm_table_tools,
    gm_tools,
    skill_check,
)
from scripts.importers import translated  # noqa: E402


EXPECTED_TABLES = {
    "balance",
    "bluff_vs_sense_motive",
    "disable_device",
    "disguise",
    "use_rope",
    "impersonate",
    "turn_undead",
    "perform",
    "ride",
    "search",
    "spot",
    "swim",
    "survival",
    "tumble",
    "actions",
    "cover_and_concealment",
    "light_and_vision",
    "breaking_objects",
    "falling_and_hazards",
    "gurps_task_modifiers",
    "gurps_familiarity",
    "gurps_size_speed_range",
    "gurps_hit_locations",
    "gurps_posture",
    "gurps_ranged_modifiers",
    "gurps_reaction",
    "gurps_fright_check",
}


class VerifiedTablesTests(unittest.TestCase):
    def test_all_expected_skill_check_tables_present_and_verified(self):
        self.assertTrue(EXPECTED_TABLES <= set(skill_check._TABLES))
        for name in EXPECTED_TABLES:
            res = skill_check.lookup(name)
            self.assertEqual(res["category"], name)
            self.assertNotIn("_missing", res["table"], f"{name} still has _missing")
        self.assertIn("1-3", skill_check.TURN_UNDEAD_RESULT)
        self.assertIn("13-15", skill_check.TURN_UNDEAD_RESULT)
        self.assertIn("fast mount or dismount (armor check penalty applies)", skill_check.RIDE_DCS[20])
        self.assertTrue(str(skill_check.GURPS_TASK_MODIFIERS["_confidence"]).startswith("VERIFIED"))
        self.assertTrue(str(skill_check.GURPS_FAMILIARITY_PENALTIES["_confidence"]).startswith("VERIFIED"))

    def test_srd_conditions_and_40k_qualities_loaded(self):
        cond_res = gm_dm_screen.lookup_dm_table(topic="conditions_35e")
        self.assertEqual(cond_res["system"], "3.5e")
        self.assertGreaterEqual(len(cond_res["table"]), 38)
        self.assertIn("blinded", cond_res["table"])
        self.assertIn("stunned", cond_res["table"])

        qual_res = gm_dm_screen.lookup_dm_table(topic="40k_weapon_qualities")
        self.assertEqual(qual_res["system"], "40k_wfrp")
        qual_blob = json.dumps(qual_res["table"])
        for token in (
            "proven",
            "drop_lowest",
            "stun_test",
            "snare",
            "stun_resist",
            "frenzied_no_parry",
            "battle_rage",
            "max_hp",
            "reroll_miss_per_round",
            "test_reroll.fear",
        ):
            self.assertIn(token, qual_blob)
        # Cross-check engine token spellings directly against live modules.
        self.assertTrue({"proven", "drop_lowest", "stun_test", "snare"} <= abilities.EXTRA["profile"])
        self.assertTrue({"proven", "drop_lowest", "stun_test", "snare"} <= translated.WEAPON_KEYS)


class DmScreenPanelsTests(unittest.TestCase):
    def test_modes_panels_and_situation_filtering(self):
        for mode in ("play", "author"):
            screen = gm_dm_screen.open_dm_screen(mode=mode)
            self.assertEqual(screen["mode"], mode)
            self.assertEqual(set(screen["panels"]), {"router", "tables", "state", "guardrails"})
            self.assertEqual(screen["panels"]["guardrails"]["mode"], mode)

        trap_screen = gm_dm_screen.open_dm_screen(mode="play", panel="router", situation="trap")
        self.assertEqual(set(trap_screen["panels"]), {"router"})
        ids = {r["id"] for r in trap_screen["panels"]["router"]["routes"]}
        self.assertIn("dmg_scene_procedures", ids)

        module_screen = gm_dm_screen.open_dm_screen(mode="author", panel="router", situation="module")
        ids_mod = {r["id"] for r in module_screen["panels"]["router"]["routes"]}
        self.assertIn("module_branch_and_continuity", ids_mod)

        combat_screen = gm_dm_screen.open_dm_screen(mode="author", panel="router", situation="combat")
        ids_cbt = {r["id"] for r in combat_screen["panels"]["router"]["routes"]}
        self.assertIn("combat_and_conditions", ids_cbt)

    def test_router_covers_every_gm_tools_mcp_tool(self):
        explicit_tools = {
            "load_gm_skill",
            "lookup_canon",
            "check_triggers",
            "resolve_rule",
            "record_campaign_change",
            "validate_gm_record",
            "plan_gm_record",
            "keep_gm_record",
            "inspect_nemesis_npc",
            "run_gm_workflow",
            "route_campaign_recovery",
            "route_campaign_inspection",
        }
        all_tools = (
            explicit_tools
            | {t.__name__ for t in gm_tools.PLANNING_TOOLS}
            | {t.__name__ for t in gm_scene.SCENE_TOOLS}
            | {t.__name__ for t in gm_dm_screen.DM_SCREEN_TOOLS}
            | {t.__name__ for t in gm_table_tools.TABLE_TOOLS}
            | {t.__name__ for t in gm_campaign_inspections.individual_inspection_tools()}
        )
        routed_tools = {t for entry in gm_dm_screen.SITUATION_ROUTER for t in entry["tools"]}
        self.assertEqual(len(all_tools), 78)
        self.assertEqual(sorted(all_tools - routed_tools), [])

    def test_lookup_dm_table_filtering_and_search(self):
        gurps_cat = gm_dm_screen.lookup_dm_table(system="gurps4")
        self.assertEqual(gurps_cat["mode"], "catalog")
        self.assertTrue(all(row["system"] == "gurps4" for row in gurps_cat["tables"]))
        self.assertGreaterEqual(len(gurps_cat["tables"]), 8)

        hits_blinded = gm_dm_screen.lookup_dm_table(query="blinded")
        self.assertGreaterEqual(hits_blinded["total_matches"], 1)
        self.assertTrue(any(h["topic"] == "conditions_35e" for h in hits_blinded["hits"]))

        hits_fright = gm_dm_screen.lookup_dm_table(system="gurps4", query="fright")
        self.assertTrue(any(h["topic"] == "gurps_fright_check" for h in hits_fright["hits"]))

        hits_proven = gm_dm_screen.lookup_dm_table(system="40k_wfrp", query="proven")
        self.assertTrue(any(h["topic"] == "40k_weapon_qualities" for h in hits_proven["hits"]))

    def test_coherence_strip_is_read_only_projection(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "scene.sqlite3"
            with closing(sqlite3.connect(db)) as conn:
                conn.execute(
                    "CREATE TABLE event(lane TEXT, subject TEXT, at INTEGER, eid TEXT, body TEXT, "
                    "PRIMARY KEY(lane,subject,eid))"
                )
                for idx, (subj, at_val, kind) in enumerate((
                    ("dock-chandler", 1, "effect"),
                    ("north-gate", 3, "award"),
                ), start=1):
                    body = json.dumps({"kind": kind, "key": f"k{idx}", "source": "test:fixture",
                                       "event_id": f"e{idx}", "at": at_val})
                    conn.execute(
                        "INSERT INTO event VALUES(?,?,?,?,?)",
                        ("U2/test/days", subj, at_val, f"e{idx}", body),
                    )
                conn.commit()
            before_bytes = db.read_bytes()
            old_env = os.environ.get("GM_SCENE_JOURNAL")
            os.environ["GM_SCENE_JOURNAL"] = str(db)
            try:
                out = gm_dm_screen.open_dm_screen(
                    mode="author",
                    panel="state",
                    lane="U2/test/days",
                    planning_model=str(ROOT / "examples" / "gm_tools" / "candlekeep.json"),
                )
            finally:
                if old_env is None:
                    os.environ.pop("GM_SCENE_JOURNAL", None)
                else:
                    os.environ["GM_SCENE_JOURNAL"] = old_env

            self.assertEqual(db.read_bytes(), before_bytes)
            state = out["panels"]["state"]
            self.assertTrue(state["read_only"])
            journal = state["scene_journal"]
            self.assertTrue(journal["present"])
            self.assertEqual(journal["active_lane"]["event_count"], 2)
            self.assertEqual(journal["active_lane"]["subjects"], ["dock-chandler", "north-gate"])
            model = state["planning_model"]
            self.assertTrue(model["present"])
            self.assertGreater(model["scene_count"], 0)
            self.assertIn("confirmed", model["fact_counts_by_status"])
            self.assertIn("Lirien", model["actors"])

    def test_v12_ergonomics_marsh_and_normalization(self):
        # Alias support: table / table_name -> topic
        marsh = gm_dm_screen.lookup_dm_table(table="marsh_and_bog")
        self.assertEqual(marsh["topic"], "marsh_and_bog")
        self.assertIn("quicksand", marsh["table"])
        swim = gm_dm_screen.lookup_dm_table(table_name="swim")
        self.assertEqual(swim["table"]["rough water"], 15)

        # Windows-1252 \u0096 normalized in prone.mdx
        prone = gm_dm_screen.lookup_dm_table(topic="conditions_35e", query="prone")
        prone_entry = next(h["value"] for h in prone["hits"] if h["key"] == "prone")
        self.assertNotIn("\u0096", prone_entry["summary"])

        # Planning model file path + npc/name aliases
        from scripts.gm import gm_planning
        candlekeep = str(ROOT / "examples" / "gm_tools" / "candlekeep.json")
        brief = gm_planning.npc_decision_brief(npc="Lirien", model=candlekeep)
        self.assertEqual(brief["actor"], "Lirien")
        branch = gm_planning.check_adventure_branch(model=candlekeep)
        self.assertIn("vault", branch["scenes"])

        # Campaign ecology tables & router entry (v1.3)
        eco = gm_dm_screen.lookup_dm_table(topic="udrp_monster_ecology", system="campaign")
        self.assertIn("layer_1a_category_d12", eco["table"])
        idx = gm_dm_screen.lookup_dm_table(topic="ecology_regional_index", system="campaign")
        self.assertEqual(len(idx["table"]["regions"]), 17)
        eco_screen = gm_dm_screen.open_dm_screen(mode="play", panel="router", situation="ecology")
        self.assertIn("ecology_and_encounter_escalation", {r["id"] for r in eco_screen["panels"]["router"]["routes"]})

        # DMG Treasure, XP/EL, and Wealth tables (v1.4)
        treas = gm_dm_screen.lookup_dm_table(topic="treasure_by_el", system="3.5e")
        self.assertEqual(treas["table"]["average_gp_by_el"]["13"], 13000)
        xp = gm_dm_screen.lookup_dm_table(topic="xp_and_el", system="3.5e")
        self.assertIn("el_pairing_rules", xp["table"])
        award = xp["table"]["xp_award_before_dividing"]
        self.assertIn("divide by the number of characters", award["party_size_rule"])
        self.assertNotIn("4 x table value", award["party_size_rule"])
        self.assertEqual(award["cr_minus_8_or_lower"], "Nothing")
        wbl = gm_dm_screen.lookup_dm_table(topic="wealth_by_level", system="3.5e")
        self.assertEqual(wbl["table"]["npc_gear_gp"]["13"], 35000)


class DmScreenCliAndMcpTests(unittest.TestCase):
    def test_cli_open_dm_screen_and_lookup_dm_table(self):
        p1 = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "gm_tools.py"), "open-dm-screen"],
            input="{}",
            capture_output=True,
            text=True,
            check=True,
        )
        d1 = json.loads(p1.stdout)
        self.assertEqual(set(d1["panels"]), {"router", "tables", "state", "guardrails"})

        p2 = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "gm_tools.py"), "lookup-dm-table"],
            input=json.dumps({"topic": "breaking_objects"}),
            capture_output=True,
            text=True,
            check=True,
        )
        d2 = json.loads(p2.stdout)
        self.assertEqual(d2["topic"], "breaking_objects")
        self.assertEqual(d2["table"]["break_dcs"]["break down iron door"], 28)

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "MCP SDK required")
    def test_mcp_stdio_tools_and_resources(self):
        asyncio.run(self._exercise_mcp())

    async def _exercise_mcp(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        params = StdioServerParameters(
            command=sys.executable,
            args=[str(ROOT / "scripts" / "gm_tools.py"), "serve"],
        )
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            tool_names = {t.name for t in (await session.list_tools()).tools}
            self.assertTrue({"open_dm_screen", "lookup_dm_table"} <= tool_names)

            res = await session.call_tool("open_dm_screen", {"mode": "author", "situation": "module"})
            self.assertFalse(res.isError, res)
            payload = json.loads(res.content[0].text)
            self.assertEqual(payload["mode"], "author")
            self.assertTrue(payload["panels"]["router"]["routes"])

            tbl = await session.call_tool("lookup_dm_table", {"topic": "turn_undead"})
            self.assertFalse(tbl.isError, tbl)
            tbl_data = json.loads(tbl.content[0].text)
            self.assertEqual(tbl_data["table"]["10-12"], "cleric's level")

            resources = {str(r.uri) for r in (await session.list_resources()).resources}
            self.assertTrue({"dm-screen://play", "dm-screen://author", "dm-screen://tables"} <= resources)
            play_res = await session.read_resource("dm-screen://play")
            self.assertIn("router", json.loads(play_res.contents[0].text)["panels"])


if __name__ == "__main__":
    unittest.main()
