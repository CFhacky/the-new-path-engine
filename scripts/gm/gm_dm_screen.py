"""4-Panel AI Dungeon Master's Screen for play and module authoring.

Exposes two MCP/CLI entry points on scripts/gm_tools.py:
  - open_dm_screen: situation -> tool router, table catalog, read-only coherence
    strip (active lane/subjects/planning facts/binaries), and mode guardrails.
  - lookup_dm_table: fast read-only lookup/search across verified 3.5e, GURPS 4e,
    SRD conditions, and 40K/WFRP translated reference tables.
"""

from __future__ import annotations

from collections import Counter
from contextlib import closing
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import sqlite3

if __package__:
    from . import gm_scene
    from .. import skill_check
else:
    import gm_scene  # type: ignore
    import skill_check  # type: ignore


ROOT = Path(__file__).resolve().parents[2]
CONDITIONS_DIR = ROOT / "vendor" / "arcanum-srd" / "condition"
RELEASE_DIR = ROOT / "native" / "target" / "release"

VALID_MODES = ("play", "author")
VALID_PANELS = ("all", "router", "tables", "state", "guardrails")
VALID_SYSTEMS = ("3.5e", "gurps4", "40k_wfrp", "campaign")


FORTY_K_WFRP_QUALITIES = {
    "weapon_qualities": {
        "Tearing": {
            "engine_key": "profile.drop_lowest",
            "effect": "Roll N+1 dice and drop the lowest N (drop_lowest=1 for Tearing).",
            "fight_search": "python fight.py --search drop_lowest --source tr",
        },
        "Proven (N)": {
            "engine_key": "profile.proven",
            "effect": "Raise any damage die result below N up to N.",
            "fight_search": "python fight.py --search proven --source tr",
        },
        "Shocking": {
            "engine_key": "profile.stun_test (kind='shocking', on_damage=True)",
            "effect": "When post-armour/Toughness damage > 0, target tests Toughness or is Stunned.",
            "fight_search": "python fight.py --search shocking --source tr",
        },
        "Concussive (N)": {
            "engine_key": "profile.stun_test (kind='concussive', modifier=-10*N)",
            "effect": "Target tests Toughness at -10*N on hit or is Stunned (no damage required).",
            "fight_search": "python fight.py --search concussive --source tr",
        },
        "Snare (N)": {
            "engine_key": "profile.snare",
            "effect": "Target tests Agility at -10*N or is entangled/immobilized until escaping.",
            "fight_search": "python fight.py --search snare --source tr",
        },
        "Primitive (N)": {
            "engine_key": "profile.primitive / profile.primitive_pen_only",
            "effect": "Caps raw die result (or Pen) at N; reflected in translated weapon profile.",
        },
        "Penetrating (Pen N)": {
            "engine_key": "profile.pen",
            "effect": "Ignores up to N points of Armour AP/DR before Toughness reduction.",
        },
    },
    "conditions_and_talents": {
        "Sound Constitution": {"engine_stat": "mod.max_hp", "effect": "Adds +N to both max and current HP."},
        "Iron Jaw": {"engine_stat": "mod.stun_resist", "effect": "Resists FFG Stunned condition at stun_resist >= 1."},
        "Frenzy / Frenzon": {"engine_stat": "mod.frenzied_no_parry", "effect": "Grants frenzy bonuses while disabling active Parry."},
        "Battle Rage": {"engine_stat": "mod.battle_rage", "effect": "Active battle-rage parry/fear interaction flag."},
        "Blademaster": {"engine_stat": "mod.reroll_miss_per_round", "effect": "1 free melee miss reroll per round (reset on turn upkeep)."},
        "Fear Favor / Jaded / Resistance (Fear)": {
            "engine_stat": "mod.test_reroll.fear",
            "effect": "Roll-twice-take-better favor on saves with contexts=['fear'] and Fear tests.",
        },
    },
    "source": "scripts/abilities.py & scripts/importers/translated.py (docs/FIGHT_ENGINE_REFERENCE.md)",
}


UDRP_MONSTER_ECOLOGY = {
    "ecology_test": "Every monster situation must pass the Ecology Test: does this creature exist here for a reason that makes biological/magical sense?",
    "layer_0_scale_d6": {
        "1": "Individual nuisance (single creature or mated pair; one patrol)",
        "2-3": "Population pressure (pack or colony overlapping operations; ongoing management)",
        "4-5": "Migration/displacement event (driven into territory; temporary but intense)",
        "6": "Apex predator establishment (large, territorial in strategic area; sustained response)",
    },
    "layer_1a_category_d12": {
        "1": "Beast (mundane): wolves, bears, boar, dire variants",
        "2": "Beast (exotic/magical): owlbears, displacer beasts, worgs",
        "3": "Aerial threat: wyverns, griffons, stirges",
        "4": "Burrowing/subterranean: ankhegs, bulettes, cave fishers",
        "5": "Aquatic/riparian: giant crocodiles, scrags",
        "6": "Insectoid/vermin (swarm): giant spiders, ettercaps, centipede swarms",
        "7": "Plant/fungal: shambling mounds, assassin vines, blights",
        "8": "Undead (ambient): old battlefields, cursed ground, planar leakage",
        "9": "Giant-kin: ogres, trolls, hill giants",
        "10": "Elemental/fey (wild): unbound elementals, dryads, brownies",
        "11": "Dragon-adjacent: drakes, wyverns, young dragon",
        "12": "Aberration/exotic: Underdark surfacing, Far Realm leakage (ecology broken)",
    },
    "layer_1b_behavior_d8": {
        "1": "Hunting in humanoid territory",
        "2": "Nesting/breeding (eggs/young complication)",
        "3": "Territorial defense (was here first)",
        "4": "Migration path conflict",
        "5": "Resource competition (water, minerals, forest)",
        "6": "Infestation/colonization in structures",
        "7": "Displacement aggression (something bigger pushed them here)",
        "8": "Symbiotic/parasitic (following caravans or exhaust)",
    },
    "layer_1c_factor_d8": {
        "1": "Seasonal change",
        "2": "Empire activity disturbed something",
        "3": "Predator/prey imbalance",
        "4": "Magical environmental shift",
        "5": "Competitor species decline",
        "6": "Food source change",
        "7": "Climate/weather anomaly",
        "8": "Ancient cycle resuming",
    },
    "layer_4a_cascade_d6": {
        "1": "No cascade (invasive/anomalous; clean removal)",
        "2-3": "Minor rebalancing (prey spike, different nuisance fills niche)",
        "4-5": "Significant shift (trade one problem for another)",
        "6": "Cascading collapse (keystone species removed; cure worse than disease)",
    },
    "seasonal_activity_d6": {
        "1": "Dormant (minimal activity; maintenance window)",
        "2-3": "Background (1-2 nuisances, maybe 1 population pressure)",
        "4-5": "Active (2-3 situations including migrations; patrols strained)",
        "6": "Surge (3-5 simultaneous situations; military redeployment)",
    },
    "play_time_roll_protocol": {
        "rapid_generation": "3-4 visible rolls on ordinary travel/transition beats (encounter threshold, human traffic, seasonal modifier).",
        "full_generation": "8-14 visible rolls for session-defining journeys or first entry into a new sector.",
        "90_10_rule": "2-3 ambient vignettes per transition: 90% non-interactive flavor, 10% optional hook; never force engagement.",
        "banned_approaches": [
            "Creatures as labeled combat encounters without ecological reason",
            "Kill-as-default (always include at least one non-lethal/bypass option)",
            "Creatures without food sources or infinite respawning",
        ],
    },
    "notion_pages": {
        "udrp_monster_ecology": "https://app.notion.com/p/334e821484b081209333e9ee9656ae4c",
        "ambiance_and_ecology_protocol": "https://app.notion.com/p/394e821484b08198a867f493ca66450f",
        "module_difficulty_ramp": "https://app.notion.com/p/383e821484b08142a557ebc9c722b8f2",
    },
    "source": "Notion: UDRP Monster Ecology Module (334e8214-84b0-8120-9333-e9ee9656ae4c) & Ambiance/Ecology Protocol (394e8214-84b0-8198-a867-f493ca66450f)",
}


ECOLOGY_REGIONAL_INDEX = {
    "master_index": "https://app.notion.com/p/392e821484b081969e48f42b18d785a9",
    "regions": {
        "Northern Sword Coast": {"tier": 1, "notion": "https://app.notion.com/p/334e821484b0810c9b5bd26b2d0f4540", "biomes": "Coastal, Neverwinter River/Wood, Spine of the World, Mere of Dead Men"},
        "Underdark": {"tier": 1, "notion": "https://app.notion.com/p/334e821484b081e5937ff2d1ddd07ef5", "biomes": "Upperdark/Forgedeep, Middledark/Menzoberranzan, Fungal Ecology"},
        "Anauroch & Eastern Deployment": {"tier": 1, "notion": "https://app.notion.com/p/334e821484b0815bafd3ec226f478afe", "biomes": "Desert Surface, Netherese Ruins, Oases, Plains of Purple Dust, Shoal of Thirst"},
        "Waterdeep Environs": {"tier": 1, "notion": "https://app.notion.com/p/392e821484b08170a795e442182960f6", "biomes": "Sewers/Undermountain, Harbor, Ardeep Forest, Rat Hills, Thornhold"},
        "Amn / Athkatla": {"tier": 1, "notion": "https://app.notion.com/p/392e821484b08143a15acffc538ca1b8", "biomes": "Cloud Peaks, Tethir Road, Small Teeth, Lake Esmel, Shoon Ruins"},
        "Tethyamar & Dalelands": {"tier": 1, "notion": "https://app.notion.com/p/392e821484b081d4bf18fb005f0fc016", "biomes": "Desertsmouth/Galena Mtns, Dalelands Forest, Moonsea, Zhentil Keep"},
        "Baldur's Gate": {"tier": 1, "notion": "https://app.notion.com/p/392e821484b08109b056e2041e7a5aed", "biomes": "Chionthar River/Canals, Wyrm's Crossing, Undercity"},
        "Trade Way": {"tier": 2, "notion": "https://app.notion.com/p/395e821484b081b8a8a7f5a6680d6ec6", "biomes": "Delimbiyr/Chionthar crossings, Fields of the Dead, Trollbark/Troll Hills, Wood of Sharp Teeth"},
        "High Road": {"tier": 2, "notion": "https://app.notion.com/p/395e821484b08174b984c97035e6b525", "biomes": "Sword Coast Lowlands, Mere of Dead Men edge, Kryptgarden, Sword Mtns"},
        "Long Road": {"tier": 2, "notion": "https://app.notion.com/p/395e821484b081a38f49c4233b020043", "biomes": "Dessarin Valley, Sumber Hills, High Moor edge, Graypeak Mtns"},
        "Cormanthor": {"tier": 3, "notion": "https://app.notion.com/p/392e821484b0814cb616d12454ea0c28", "biomes": "Myth Drannor, Tangled Trees, Elven Court Ruins"},
        "Cormyr": {"tier": 3, "notion": "https://app.notion.com/p/392e821484b081fdbc2ce1541ce081a2", "biomes": "Hullack Forest, Storm Horns, Goblin Marches, Thunder Peaks"},
        "Sembia": {"tier": 3, "notion": "https://app.notion.com/p/392e821484b081af9cc0fc41042ba647", "biomes": "Selgaunt Coast, Arch Wood, Sembia-Dalelands Corridor"},
        "Calimshan / Shoon Coast": {"tier": 3, "notion": "https://app.notion.com/p/392e821484b081e68758ee7b43bccea7", "biomes": "Calim Desert, Marching Mtns, Shoon Ruins"},
        "Luruar / Silver Marches": {"tier": 3, "notion": "https://app.notion.com/p/392e821484b0816a8903f899d4dc3a13", "biomes": "Moonwood, Rauvin Vale, Nether/Rauvin Mtns, Evermoors"},
        "Phlegethos": {"tier": 4, "notion": "https://app.notion.com/p/392e821484b08137aeabd11074b8a785", "biomes": "Abriymoch Environs, Native Wildlife vs Imported Servants"},
        "Arvandor": {"tier": 4, "notion": "https://app.notion.com/p/392e821484b0813298fad1b5743eadd4", "biomes": "Arvandor Above, Gruumsh Wound, Guardians"},
    },
    "hardening_rule": "Every module must carry Difficulty Ramp options to harden BOTH regular mobs and bosses (never mid-fight inflation), plus a biome-grounded ecology roll table.",
    "source": "Notion: Ecology Master Index (392e8214-84b0-8196-9e48-f42b18d785a9)",
}


SITUATION_ROUTER = [
    {
        "id": "dm_screen_open",
        "situation": "Orient at session start, turn boundary, or module-authoring pass",
        "modes": ["play", "author"],
        "tools": ["open_dm_screen", "lookup_dm_table"],
        "cli": "python scripts/gm_tools.py open-dm-screen",
        "when": "First step whenever you need to choose the right GM tool, check active state coherence, or look up book tables.",
        "guardrail": "Keep open_dm_screen read-only; route writes only through remember_scene or record_campaign_change.",
    },
    {
        "id": "skill_task_dc",
        "situation": "Resolve an ad-hoc 3.5e skill check, GURPS task roll, action economy AoO, lighting, cover, or break DC",
        "modes": ["play", "author"],
        "tools": ["lookup_dm_table", "resolve_rule"],
        "cli": "python scripts/gm_tools.py lookup-dm-table",
        "when": "A player climbs, hides, searches, tumbles, disarms, turns undead, breaks a door, or rolls a GURPS task/reaction/fright check.",
        "guardrail": "Look up the book DC/modifier before rolling; print visible real dice via resolve_rule / skill_check.",
    },
    {
        "id": "combat_and_conditions",
        "situation": "Find converted fighters/weapons/spells/conditions, test encounter balance, or resolve a fused combat round",
        "modes": ["play", "author"],
        "tools": ["resolve_rule", "lookup_dm_table"],
        "cli": "python fight.py --search <term> --source tr && python fight.py --inspect <selector>",
        "when": "Inspecting conditions (3.5e SRD / 40K qualities), composing + add-ons, or running multi-seed combat tests with --count.",
        "guardrail": "Consult docs/FIGHT_ENGINE_REFERENCE.md before inventing custom rule keys; disclose any omitted caveats.",
    },
    {
        "id": "ecology_and_encounter_escalation",
        "situation": "Roll visible UDRP monster ecology, introduce region-relevant mobs, or harden mobs and bosses via Difficulty Ramp",
        "modes": ["play", "author"],
        "tools": ["lookup_dm_table", "lookup_canon", "resolve_rule"],
        "cli": "python scripts/gm_tools.py lookup-dm-table (topic=udrp_monster_ecology | ecology_regional_index)",
        "when": "Transitioning locations, rolling wilderness/fen/road ecology, adding biome-fitting mobs, or scaling hardened mob/boss statlines for steamrolling parties.",
        "guardrail": "Pass the Ecology Test (no off-biome or banned-type mobs), roll visibly, harden both mobs and bosses before round 1 (never mid-fight inflation), and include a non-lethal/bypass option.",
    },
    {
        "id": "treasure_xp_and_rewards",
        "situation": "Calibrate encounter treasure, boss/NPC carried gear, XP awards, EL math, and party wealth-by-level",
        "modes": ["play", "author"],
        "tools": ["lookup_dm_table"],
        "cli": "python scripts/gm_tools.py lookup-dm-table (topic=treasure_by_el | xp_and_el | wealth_by_level)",
        "when": "Stocking rooms, equipping classed bosses/NPCs, calculating XP/EL, or auditing module rewards against party tier.",
        "guardrail": "Match DMG treasure-by-EL and NPC gear values; list carried gear, salvage, weight, provenance, resale value, and evidence — never leave rooms empty or double-count.",
    },
    {
        "id": "campaign_skill_and_canon",
        "situation": "Load pinned GM skills or look up controlling Notion canon rulings and supersession",
        "modes": ["play", "author"],
        "tools": ["load_gm_skill", "lookup_canon"],
        "cli": "python scripts/gm_tools.py lookup-canon <term>",
        "when": "Opening a campaign arc or checking whether a rule/fact was superseded in the Canon Change Log.",
        "guardrail": "Notion Canon Change Log overrides repository defaults; preserve conflicting candidates instead of guessing.",
    },
    {
        "id": "trigger_register",
        "situation": "Check whether campaign clocks, location gates, or Atiesh socket triggers have fired",
        "modes": ["play", "author"],
        "tools": ["check_triggers"],
        "cli": "python scripts/gm_tools.py check-triggers",
        "when": "Session opening, scene transition, or checking whether a queued module's firing condition is met.",
        "guardrail": "Never fire a gated module by GM fiat when its trigger condition is unmet.",
    },
    {
        "id": "npc_engagement",
        "situation": "Player singles out a civilian, merchant, hireling, or unnamed local NPC",
        "modes": ["play"],
        "tools": ["engage_npc", "decide_npc", "remember_scene"],
        "cli": "python scripts/gm_tools.py engage-npc",
        "when": "First contact with a local role, trade negotiation, favor request, or novel player ask.",
        "guardrail": "Confirm newly generated profiles with remember_scene once played; keep NPC private briefs backstage.",
    },
    {
        "id": "witness_evidence",
        "situation": "Civilian/NPC gives spoken testimony or a signed written statement a PC can carry away",
        "modes": ["play"],
        "tools": ["prepare_witness_statement", "remember_scene"],
        "cli": "python scripts/gm_tools.py prepare-witness-statement",
        "when": "Before reading aloud or signing any evidentiary claim from a witness's journal.",
        "guardrail": "Never include claims in witness wording that lack firsthand/recorded witness evidence.",
    },
    {
        "id": "dmg_scene_procedures",
        "situation": "Resolve first contact, divination, exposure/respiratory gear, pursuit, traps/site features, planar crossing, market, or XP awards",
        "modes": ["play", "author"],
        "tools": ["scene_tool_index", "run_gm_procedure", "remember_scene"],
        "cli": "python scripts/gm_tools.py scene-tool-index",
        "when": "One of the twelve DMG scene triggers occurs at the table (first_contact, divination, exposure, pursuit, planar_arrival, unusual_action, site_feature, encounter_review, item_conflict, local_market, item_work, social_advancement).",
        "guardrail": "Reveal only scoped player views (never full GM-only output); commit resolved effects/awards via remember_scene.",
    },
    {
        "id": "nemesis_desk",
        "situation": "Inspect a recurring Nemesis NPC's live state, equipment, learned evidence, and return eligibility",
        "modes": ["play", "author"],
        "tools": ["inspect_nemesis_npc"],
        "cli": "python scripts/gm_tools.py inspect-nemesis-npc",
        "when": "Checking what a recurring antagonist knows, holds, or can field in the active campaign.",
        "guardrail": "Requires local Nemesis Desk running; never narrate actions relying on evidence the NPC has not learned.",
    },
    {
        "id": "module_branch_and_continuity",
        "situation": "Author or validate an adventure module's scene prerequisite graph and NPC schedule/custody continuity",
        "modes": ["author"],
        "tools": ["check_adventure_branch", "check_continuity", "npc_decision_brief", "trace_information"],
        "cli": "python scripts/gm_tools.py check-adventure-branch",
        "when": "Drafting scenes, checking travel gaps or overlapping NPC commitments, ranking NPC moves, or verifying clue propagation.",
        "guardrail": "Keep unknown facts three-valued (unknown/proposed vs confirmed); model travel windows on one named clock.",
    },
    {
        "id": "ruling_impact_audit",
        "situation": "Check which module drafts, docs, or Notion pages depend on a changed rule or retired wording",
        "modes": ["author", "play"],
        "tools": ["ruling_impact_report"],
        "cli": "python scripts/gm_tools.py ruling-impact-report",
        "when": "After a Canon Change Log ruling or schema revision that might invalidate older phrasing.",
        "guardrail": "Disclose skipped files or unread external pages explicitly.",
    },
    {
        "id": "record_and_session_close",
        "situation": "File ordinary GM notes, commit canonical XP/spend/knowledge changes, or close a session",
        "modes": ["play", "author"],
        "tools": ["plan_gm_record", "keep_gm_record", "validate_gm_record", "record_campaign_change", "reconcile_session_close"],
        "cli": "python scripts/gm_tools.py validate-gm-record",
        "when": "Saving ordinary Notion notes, verifying readbacks, recording Canon Change Log events, or closing a U2 session.",
        "guardrail": "Validate readbacks after every Notion write; commit Canon Change Log changes only with exact receipts.",
    },
    {
        "id": "workflow_and_recovery",
        "situation": "Run multi-step Arik/Shi'van table workflows or recover/route a paused hosted campaign scene",
        "modes": ["play", "author"],
        "tools": ["run_gm_workflow", "route_campaign_recovery", "route_campaign_inspection"],
        "cli": "python scripts/gm_tools.py run-gm-workflow",
        "when": "Starting an Arik/Shi'van table workflow or routing natural-language inspection/recovery requests.",
        "guardrail": "Follow returned skill, source, and continuation receipts strictly before narrating.",
    },
    {
        "id": "campaign_inspections_combat_and_effects",
        "situation": "Inspect live combat loadouts, reactions, persistent effects, parity, paper doll, turn budget, or unsupported declarations",
        "modes": ["play", "author"],
        "tools": [
            "inspect_reaction_windows",
            "inspect_persistent_effects",
            "inspect_live_loadout",
            "inspect_ability_bindings",
            "compare_combat_parity",
            "project_paper_doll",
            "preflight_turn_budget",
            "audit_resource_recovery",
            "gate_player_declaration",
            "resume_paused_encounter",
            "review_unsupported_action",
        ],
        "cli": "python scripts/gm_tools.py gate-player-declaration",
        "when": "Validating player combat declarations, paper-doll projection, resource recovery, or paused encounters.",
        "guardrail": "Never bypass failed declaration gates or unsupported action refusals silently.",
    },
    {
        "id": "campaign_inspections_world_and_people",
        "situation": "Inspect historical state, artifact custody, intelligent items, oaths, expedition sites, NPC identities/beliefs, or player knowledge",
        "modes": ["play", "author"],
        "tools": [
            "inspect_historical_state",
            "inspect_artifact_custody",
            "inspect_intelligent_item",
            "inspect_oath_bargain",
            "inspect_attribution",
            "inspect_expedition_site",
            "inspect_access_permissions",
            "inspect_npc_identity",
            "inspect_npc_substitutions",
            "replay_npc_belief_corrections",
            "inspect_adventure_itinerary",
            "inspect_atlas_geometry",
            "check_player_knowledge",
            "build_investigation_evidence_board",
        ],
        "cli": "python scripts/gm_tools.py inspect-adventure-itinerary",
        "when": "Auditing custody/oaths, NPC belief drift, atlas/itinerary stops, or what a PC actually knows.",
        "guardrail": "Keep player-visible summaries filtered through check_player_knowledge.",
    },
    {
        "id": "campaign_inspections_ops_and_clocks",
        "situation": "Audit event collisions, deferred dice, partial closes, retcons, checkpoints, rulings, or debriefs",
        "modes": ["play", "author"],
        "tools": [
            "inspect_event_collisions",
            "inspect_deferred_check_queue",
            "inspect_interrupted_handoff",
            "inspect_partial_close",
            "inspect_advancement",
            "inspect_retcon_impacts",
            "inspect_multi_lane_resume",
            "inspect_source_bindings",
            "inspect_installed_capabilities",
            "inspect_pre_response_procedure",
            "inspect_authority_discrepancies",
            "compare_hypothetical_branches",
            "compare_project_regression",
            "compare_campaign_checkpoints",
            "preview_debrief_delivery",
            "build_redacted_player_recap",
            "preview_ruling_change",
            "verify_cross_gm_receipt",
        ],
        "cli": "python scripts/gm_tools.py inspect-pre-response-procedure",
        "when": "Checking pre-response receipts, branch regressions, cross-GM receipts, or player recaps.",
        "guardrail": "Bind every claim to opened source evidence; do not mask checkpoint mismatches.",
    },
    {
        "id": "table_logistics_and_command",
        "situation": "Run read-only table logistics: dispatches, cross-lane clocks, office mandates, crew, supply, treasury, critical path, orders, world moves",
        "modes": ["play", "author"],
        "tools": [
            "trace_dispatch_delivery",
            "forecast_cross_lane_clocks",
            "check_office_mandate",
            "check_crew_availability",
            "forecast_route_supply",
            "audit_treasury_commitments",
            "forecast_project_critical_path",
            "preview_delegated_order",
            "preview_world_moves_while_waiting",
        ],
        "cli": "python scripts/gm_tools.py forecast-cross-lane-clocks",
        "when": "Forecasting empire/table logistics, travel clocks, treasury commitments, or background world moves.",
        "guardrail": "Keep forecasts strictly read-only until outcomes are committed through the proper recorder.",
    },
]


TABLE_META = {
    "balance": ("3.5e", "PH p.67", "VERIFIED"),
    "bluff_vs_sense_motive": ("3.5e", "PH p.68", "VERIFIED"),
    "disable_device": ("3.5e", "PH p.72-73", "VERIFIED"),
    "disguise": ("3.5e", "PH p.73", "VERIFIED"),
    "use_rope": ("3.5e", "PH p.86", "VERIFIED"),
    "impersonate": ("3.5e", "PH p.73", "VERIFIED"),
    "turn_undead": ("3.5e", "PH p.159 (Table 8-9)", "VERIFIED"),
    "perform": ("3.5e", "PH p.79", "VERIFIED"),
    "ride": ("3.5e", "PH p.80", "VERIFIED"),
    "search": ("3.5e", "PH p.81", "VERIFIED"),
    "spot": ("3.5e", "PH p.83", "VERIFIED"),
    "swim": ("3.5e", "PH p.84", "VERIFIED"),
    "survival": ("3.5e", "PH p.88-89", "VERIFIED"),
    "tumble": ("3.5e", "PH p.85", "VERIFIED"),
    "actions": ("3.5e", "PH p.133-160", "VERIFIED"),
    "cover_and_concealment": ("3.5e", "PH p.150-152, DMG p.60", "VERIFIED"),
    "light_and_vision": ("3.5e", "PH p.165 (Table 9-7)", "VERIFIED"),
    "breaking_objects": ("3.5e", "PH p.165-166 (Tables 9-8 to 9-12)", "VERIFIED"),
    "falling_and_hazards": ("3.5e", "DMG p.303-305", "VERIFIED"),
    "marsh_and_bog": ("3.5e", "DMG p.88 (Marsh Terrain)", "VERIFIED"),
    "treasure_by_el": ("3.5e", "DMG p.51-55 (Table 3-3) & p.127", "VERIFIED"),
    "xp_and_el": ("3.5e", "DMG p.38 (Table 2-6) & p.49", "VERIFIED"),
    "wealth_by_level": ("3.5e", "DMG p.135 (Table 5-1) & p.127 (Table 4-23)", "VERIFIED"),
    "conditions_35e": ("3.5e", "vendor/arcanum-srd/condition/*.mdx (SRD 3.5e)", "VERIFIED"),
    "gurps_task_modifiers": ("gurps4", "GURPS 4e Basic Set: Campaigns p.345-346", "VERIFIED"),
    "gurps_familiarity": ("gurps4", "GURPS 4e Basic Set: Characters p.23, 168-169 & Campaigns p.345", "VERIFIED"),
    "gurps_size_speed_range": ("gurps4", "GURPS 4e Basic Set: Campaigns p.550-551", "VERIFIED"),
    "gurps_hit_locations": ("gurps4", "GURPS 4e Basic Set: Campaigns p.552", "VERIFIED"),
    "gurps_posture": ("gurps4", "GURPS 4e Basic Set: Campaigns p.551", "VERIFIED"),
    "gurps_ranged_modifiers": ("gurps4", "GURPS 4e Basic Set: Campaigns p.548", "VERIFIED"),
    "gurps_reaction": ("gurps4", "GURPS 4e Basic Set: Campaigns p.560-561", "VERIFIED"),
    "gurps_fright_check": ("gurps4", "GURPS 4e Basic Set: Campaigns p.360-361", "VERIFIED"),
    "40k_weapon_qualities": ("40k_wfrp", "scripts/abilities.py & scripts/importers/translated.py", "VERIFIED"),
    "udrp_monster_ecology": ("campaign", "Notion: UDRP Monster Ecology Module (334e8214-84b0-8120-9333-e9ee9656ae4c)", "VERIFIED"),
    "ecology_regional_index": ("campaign", "Notion: Ecology Master Index (392e8214-84b0-8196-9e48-f42b18d785a9)", "VERIFIED"),
}


GUARDRAILS = {
    "play": [
        "Canon authority: Notion Canon Change Log and governing Notion pages win on any conflict.",
        "Real dice only: consult lookup_dm_table before rolling; never invent a DC when a book table exists.",
        "Ecology & escalation: use visible ecology rolls (udrp_monster_ecology + matching regional Notion ecology table) to introduce biome-relevant mobs; apply hardened mob/boss statlines only on steamroll triggers before Round 1.",
        "Knowledge firewall: reveal only what the PC observes; never echo GM-only views or unlearned NPC secrets.",
        "State hygiene: commit played events through remember_scene / record_campaign_change; previews write nothing.",
        "Player agency: stop at genuine PC choices and never decide a PC's spoken answer or build choice.",
    ],
    "author": [
        "Canon & queue anchor: verify module slot, firing gate, and NPC continuity against Notion + check_triggers before drafting.",
        "Format audit & register lock: load adventure-arc-builder (3ade8214-84b0-81c6-92d7-cc54e2227e1c), hybrid-module-generator (3aee8214-84b0-813e-884d-fe4cbd9dba63), prose-register-recalibration (42ae8214-84b0-81f2-bbde-c3b09edb0948), and one finished same-arc sibling module before writing prose.",
        "Reuse engine catalog first: query python fight.py --search <term> --source fighters|tr and --inspect before writing custom sheets.",
        "Hardening & ecology required: include Difficulty Ramp hardened statlines for BOTH mobs and bosses (not just the boss) plus a biome-grounded DM Screen ecology roll table from ecology_regional_index / udrp_monster_ecology.",
        "DM-screen rewards & evidence audit: use lookup_dm_table (treasure_by_el, xp_and_el, wealth_by_level) to stock every encounter with DMG-calibrated loot, boss carried gear, salvage/provenance, exact XP/EL, and recoverable evidence/intel.",
        "Schema fidelity: author custom rules strictly from docs/FIGHT_ENGINE_REFERENCE.md; verify Python-Rust parity.",
        "Honest coverage: flag any translated open-mechanics omitted lines clearly as GM-resolved table notes.",
        "Playtest before shipping: run fight.py --count 20 with the full expected party on key encounters and validate scene graphs with check_adventure_branch and check_continuity.",
    ],
}


@lru_cache(maxsize=1)
def _load_srd_conditions() -> dict[str, dict]:
    """Load the 3.5e SRD condition entries from vendor/arcanum-srd/condition/*.mdx."""
    entries: dict[str, dict] = {}
    if not CONDITIONS_DIR.is_dir():
        return entries
    for path in sorted(CONDITIONS_DIR.glob("*.mdx")):
        text = path.read_text(encoding="utf-8")
        name = path.stem.replace("-", " ").title()
        category = ""
        if text.startswith("---"):
            parts = text.split("---", 2)
            if len(parts) == 3:
                front, body = parts[1], parts[2]
                m_name = re.search(r"^\s*name:\s*(.+?)\s*$", front, re.MULTILINE)
                m_cat = re.search(r"^\s*category:\s*(.+?)\s*$", front, re.MULTILINE)
                if m_name:
                    name = m_name.group(1).strip().strip("'\"")
                if m_cat:
                    category = m_cat.group(1).strip().strip("'\"")
            else:
                body = text
        else:
            body = text
        lore_split = re.split(r"^##\s+Lore\b", body, maxsplit=1, flags=re.MULTILINE)[0]
        cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", lore_split)
        cleaned = cleaned.replace("\u0096", "\u2013").replace("\u0097", "\u2014")
        cleaned = " ".join(cleaned.replace("**", "").split())
        entries[path.stem] = {
            "name": name,
            "category": category or "condition",
            "summary": cleaned,
            "source": f"vendor/arcanum-srd/condition/{path.name}",
        }
    return entries


def _all_tables() -> dict[str, tuple[str, str, str, dict]]:
    out: dict[str, tuple[str, str, str, dict]] = {}
    for key, table in skill_check._TABLES.items():
        system, source, confidence = TABLE_META[key]
        out[key] = (system, table.get("source", source) if isinstance(table, dict) else source, confidence, table)
    srd = _load_srd_conditions()
    out["conditions_35e"] = ("3.5e", TABLE_META["conditions_35e"][1], "VERIFIED", srd)
    out["40k_weapon_qualities"] = ("40k_wfrp", TABLE_META["40k_weapon_qualities"][1], "VERIFIED", FORTY_K_WFRP_QUALITIES)
    out["udrp_monster_ecology"] = ("campaign", TABLE_META["udrp_monster_ecology"][1], "VERIFIED", UDRP_MONSTER_ECOLOGY)
    out["ecology_regional_index"] = ("campaign", TABLE_META["ecology_regional_index"][1], "VERIFIED", ECOLOGY_REGIONAL_INDEX)
    return out


def _entry_count(payload) -> int:
    if not isinstance(payload, dict):
        return len(payload) if isinstance(payload, list) else 1
    return sum(1 for k in payload if not str(k).startswith("_") and k != "source")


def _table_catalog(system: str | None = None) -> list[dict]:
    tables = _all_tables()
    catalog = []
    for key in sorted(tables):
        sys_tag, source, confidence, payload = tables[key]
        if system and sys_tag != system:
            continue
        catalog.append({
            "topic": key,
            "system": sys_tag,
            "source": source,
            "confidence": confidence,
            "entry_count": _entry_count(payload),
        })
    return catalog


def _search_tables(query: str, *, topic: str | None = None, system: str | None = None, limit: int = 40) -> dict:
    q = query.strip().casefold()
    if not q:
        raise ValueError("Supply a non-empty query string")
    tables = _all_tables()
    if topic and topic != "list" and topic not in tables:
        raise ValueError(f"Unknown DM table topic {topic!r}. Valid: {sorted(tables)}")
    hits = []
    for key in sorted(tables):
        if topic and topic != "list" and key != topic:
            continue
        sys_tag, source, _conf, payload = tables[key]
        if system and sys_tag != system:
            continue
        if isinstance(payload, dict):
            if q in key.casefold() and q not in " ".join(str(k) for k in payload).casefold():
                hits.append({"topic": key, "system": sys_tag, "key": "_table", "value": source})
            for item_key, item_val in payload.items():
                if str(item_key) == "source" or str(item_key).startswith("_"):
                    continue
                blob = f"{key} {item_key} {json.dumps(item_val, ensure_ascii=False, sort_keys=True)}".casefold()
                if q in blob:
                    hits.append({
                        "topic": key,
                        "system": sys_tag,
                        "key": str(item_key),
                        "value": item_val,
                    })
    total = len(hits)
    return {
        "mode": "search",
        "query": query,
        "system": system,
        "topic": topic,
        "total_matches": total,
        "hits": hits[:limit],
        "truncated": total > limit,
    }


def lookup_dm_table(
    topic: str | None = None,
    system: str | None = None,
    query: str | None = None,
    table: str | None = None,
    table_name: str | None = None,
) -> dict:
    """Look up book-RAW DM Screen tables (3.5e, GURPS 4e, SRD conditions, 40K/WFRP).

    Pass ``topic`` (or alias ``table`` / ``table_name``) to fetch one full table,
    ``query`` to search across tables, or omit both (optionally setting ``system``)
    to list available topics.
    """
    topic = topic or table or table_name
    if system is not None and system not in VALID_SYSTEMS:
        raise ValueError(f"Unknown system {system!r}. Valid: {list(VALID_SYSTEMS)}")
    tables = _all_tables()
    if query is not None and query.strip():
        return _search_tables(query, topic=topic, system=system)
    if topic is not None and topic != "list":
        if topic not in tables:
            raise ValueError(f"Unknown DM table topic {topic!r}. Valid: {sorted(tables)}")
        sys_tag, source, confidence, payload = tables[topic]
        if system and sys_tag != system:
            raise ValueError(f"Topic {topic!r} belongs to system {sys_tag!r}, not {system!r}")
        return {
            "mode": "table",
            "topic": topic,
            "system": sys_tag,
            "source": source,
            "confidence": confidence,
            "table": payload,
        }
    return {
        "mode": "catalog",
        "system": system,
        "tables": _table_catalog(system=system),
    }


def _match_routes(mode: str, situation: str | None) -> dict:
    mode_routes = [r for r in SITUATION_ROUTER if mode in r["modes"]]
    if not situation or not situation.strip():
        return {"routes": mode_routes, "filtered_by": None, "fallback_used": False}
    terms = [t for t in situation.casefold().split() if t]
    matched = []
    for route in mode_routes:
        haystack = " ".join([
            route["id"],
            route["situation"],
            route["when"],
            " ".join(route["tools"]),
            route["cli"],
        ]).casefold()
        if all(term in haystack for term in terms):
            matched.append(route)
    if not matched:
        # Retry with OR matching before falling back to the full mode list.
        matched = [
            route for route in mode_routes
            if any(
                term in " ".join([route["id"], route["situation"], route["when"], " ".join(route["tools"])]).casefold()
                for term in terms
            )
        ]
    if matched:
        return {"routes": matched, "filtered_by": situation, "fallback_used": False}
    return {"routes": mode_routes, "filtered_by": situation, "fallback_used": True}


def _inspect_scene_journal(lane: str | None, subject: str | None, at: int | None) -> dict:
    path = gm_scene.dbpath()
    info: dict = {"path": str(path), "present": path.is_file(), "read_only": True}
    if not path.is_file():
        return info
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=5)) as conn:
        has_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='event'"
        ).fetchone()
        if not has_table:
            info["lanes"] = []
            return info
        lane_rows = conn.execute(
            "SELECT lane, COUNT(*), MAX(at) FROM event GROUP BY lane ORDER BY lane"
        ).fetchall()
        info["lanes"] = [{"lane": row[0], "events": row[1], "latest_at": row[2]} for row in lane_rows]
        if lane:
            params: list = [lane]
            where = ["lane = ?"]
            if subject:
                where.append("subject = ?")
                params.append(subject)
            if at is not None:
                gm_scene.tick(at)
                where.append("at <= ?")
                params.append(at)
            clause = " AND ".join(where)
            rows = conn.execute(
                f"SELECT subject, at, eid, body FROM event WHERE {clause} ORDER BY at, rowid",
                params,
            ).fetchall()
            subjects = sorted({r[0] for r in rows})
            kinds: Counter = Counter()
            recent = []
            for subj, tick_val, eid, body_raw in rows:
                try:
                    body = json.loads(body_raw)
                except ValueError:
                    body = {}
                kind = body.get("kind", "unknown")
                kinds[kind] += 1
                recent.append({
                    "subject": subj,
                    "at": tick_val,
                    "event_id": eid,
                    "kind": kind,
                    "source": body.get("source"),
                })
            info["active_lane"] = {
                "lane": lane,
                "subject_filter": subject,
                "at_ceiling": at,
                "subjects": subjects,
                "event_count": len(rows),
                "kinds": dict(sorted(kinds.items())),
                "latest_at": max((r[1] for r in rows), default=None),
                "recent_events": recent[-5:],
            }
    return info


def _inspect_planning_model(planning_model: str | None) -> dict:
    raw_ref = planning_model if planning_model is not None else os.environ.get("GM_TOOLS_PLANNING_MODEL", "")
    if not raw_ref or not raw_ref.strip():
        return {"present": False, "source": None}
    if raw_ref.startswith(("http://", "https://")):
        return {
            "present": True,
            "source": raw_ref,
            "remote_notion_page": True,
            "note": "Remote Notion planning URL; pass directly to check_adventure_branch / check_continuity.",
        }
    p = Path(raw_ref).expanduser()
    if not p.is_file():
        return {"present": False, "source": str(p), "error": "planning model file not found"}
    data = json.loads(p.read_text(encoding="utf-8-sig"))
    facts = data.get("facts") or {}
    fact_counts = Counter(
        str(v.get("status", "unknown")) if isinstance(v, dict) else "raw"
        for v in facts.values()
    )
    actor_map = data.get("npcs") if isinstance(data.get("npcs"), dict) else data.get("actors")
    return {
        "present": True,
        "source": str(p),
        "scope": data.get("scope"),
        "source_count": len(data.get("sources") or {}),
        "fact_counts_by_status": dict(sorted(fact_counts.items())),
        "scene_count": len(data.get("scenes") or {}),
        "actors": sorted(actor_map.keys()) if isinstance(actor_map, dict) else [],
    }


def _binary_status() -> dict[str, bool]:
    ext = ".exe" if os.name == "nt" else ""
    return {
        name: (RELEASE_DIR / f"{name}{ext}").is_file()
        for name in ("new-path-kernel", "new-path-fight", "gm-scene", "gm-plan")
    }


def _coherence_strip(lane: str | None, subject: str | None, at: int | None, planning_model: str | None) -> dict:
    loaded_families = {
        "dm_screen": True,
        "planning": Path(__file__).with_name("gm_planning.py").is_file(),
        "scene": Path(__file__).with_name("gm_scene.py").is_file(),
        "table_tools": Path(__file__).with_name("gm_table_tools.py").is_file(),
        "campaign_inspections": Path(__file__).with_name("gm_campaign_inspections.py").is_file(),
        "workflow": Path(__file__).with_name("gm_workflow.py").is_file(),
    }
    return {
        "read_only": True,
        "loaded_tool_families": loaded_families,
        "scene_journal": _inspect_scene_journal(lane, subject, at),
        "planning_model": _inspect_planning_model(planning_model),
        "native_binaries": _binary_status(),
        "fight_discovery": {
            "reference": "docs/FIGHT_ENGINE_REFERENCE.md",
            "search_cli": "python fight.py --search <term> --source tr",
            "inspect_cli": "python fight.py --inspect <selector>",
        },
    }


def open_dm_screen(
    mode: str = "play",
    panel: str = "all",
    situation: str | None = None,
    lane: str | None = None,
    subject: str | None = None,
    at: int | None = None,
    planning_model: str | None = None,
) -> dict:
    """Open the 4-panel AI Dungeon Master's Screen (read-only cockpit).

    Panels:
      - router: Situation -> exact MCP tool / CLI selector.
      - tables: Verified book-RAW reference table catalog (use lookup_dm_table to query).
      - state: Live read-only coherence strip (scene SQLite journal, planning model, binaries).
      - guardrails: Mode-specific play or module-authoring rules checklist.
    """
    if mode not in VALID_MODES:
        raise ValueError(f"Unknown mode {mode!r}. Valid: {list(VALID_MODES)}")
    if panel not in VALID_PANELS:
        raise ValueError(f"Unknown panel {panel!r}. Valid: {list(VALID_PANELS)}")

    selected = ("router", "tables", "state", "guardrails") if panel == "all" else (panel,)
    panels: dict = {}
    if "router" in selected:
        panels["router"] = _match_routes(mode, situation)
    if "tables" in selected:
        panels["tables"] = {
            "catalog": _table_catalog(),
            "lookup_hint": "Call lookup_dm_table(topic=..., system=..., query=...) to inspect or search any table.",
        }
    if "state" in selected:
        panels["state"] = _coherence_strip(lane, subject, at, planning_model)
    if "guardrails" in selected:
        panels["guardrails"] = {
            "mode": mode,
            "checklist": GUARDRAILS[mode],
        }

    return {
        "mode": mode,
        "panel": panel,
        "panels": panels,
        "next_step_hint": (
            "Pick the matching route from panels.router, inspect any DC/modifier with lookup_dm_table, "
            "or run fight.py --search/--inspect for combat rules."
        ),
    }


DM_SCREEN_TOOLS = (open_dm_screen, lookup_dm_table)
