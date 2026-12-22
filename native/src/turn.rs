//! One complete roster turn owned by the kernel.
//!
//! The request carries the encounter state (compiled sheets included), the
//! declaration and a retained dice tape. The kernel runs the turn from the
//! declaration to the committed events and next state: round and turn upkeep,
//! declaration checks, target choice, eligibility, the window sequence, costs,
//! the strike with its active defense, injury, the critical table, expiry and
//! the end of the turn. Python supplies the state and renders the log; it is
//! never asked whether an action is legal or what step comes next.
//!
//! Supported slice: two actors on opposing teams whose sheets hold main-action
//! abilities (melee and touch-ray profiles, energy spells, summons) with a
//! hybrid Parry and daily spell pools; invisibility (the scene flag and the
//! spell's modifiers), sight limits, perceived lists, every sense against an
//! unseen creature, Listen checks and note_scent run,
//! and scene zones (terrain.py) decide route cost, Tumble surfaces, sight,
//! concealment and blocked paths, with pinpoint fixes and occupied-space passage. Injury and
//! expiry: active modifiers to accuracy, damage, AC, the defense rating and
//! turn suppression (skip / dazed / forgo_turn) expire at the acting unit's turn start
//! or end; cooldowns, prepared (spent) abilities and round/turn pools gate and
//! pay for abilities; a profile may strike to subdue (nonlethal base and Fury
//! packets), leaving a creature staggered (one move or standard action) or
//! unconscious (out of the fight); an active form may recover HP at round
//! upkeep, raise the Parry rating or make the creature immune to criticals.
//! A defender may carry the fused flags (All-Out, absent head, neck or
//! brain, mob and leader-down) and a declared stance price, which its own
//! turn start unwinds.
//! Turns may move along a declared route, cast with Concentration,
//! and declare or trigger Ready on the initiative timeline (`main.rs`
//! scheduler). A creature with a named melee opportunity rule takes its
//! attack of opportunity when an adjacent enemy casts; damage forces
//! Concentration, and a caster the attack disables keeps the slot. A resolved
//! single-target energy spell runs in the kernel (spell resistance, packets,
//! typed damage). Leaving a threatened square by more than 5 ft (or passing
//! through a reach sphere) provokes the same attack of opportunity, resolved
//! before the mover's position changes; a withdrawal protects its first
//! square, the move/main trade follows the actor's `standard` list, and a
//! passed Mobility receipt adds +4 AC against the attack. An energy drop to
//! zero HP, summoning and ray damage stay unsupported. Anything else
//! returns
//! `{"unsupported": reason}` before the turn starts, or at the step that needs
//! it, so a test can never pass by handing execution back to Python.
//!
//! Replies: `{"state", "log", "checkpoints", "transitions"}` for an accepted
//! turn; `{"rejected", "checkpoints", "transitions"}` for a declaration the
//! rules refuse (the caller's state is untouched); `{"unsupported"}`.
//! Checkpoints follow `scripts/event_trace.py`, so the Python combat log can
//! record and render a kernel turn exactly as it records a Python one.

use std::rc::Rc;
use serde_json::{json, Map, Value};

use crate::{critical, transitions};

pub enum Stop {
    Rejected(String),
    Unsupported(String),
}

type R<T> = Result<T, Stop>;

/// roster.start's dodge_override: a labelled fixture value, never a conversion.
fn dodge_override(v: &Value) -> bool {
    v.as_object().is_some_and(|o| {
        o.len() == 2
            && o.get("value").is_some_and(|x| is_int(x) && x.as_i64().is_some_and(|x| x >= 0))
            && o.get("label").and_then(Value::as_str).is_some_and(|l| !l.trim().is_empty())
    })
}
/// abilities.CREATURE_TYPES: OpenTemple MonsterCategory.cs:3-20.
pub(crate) const CREATURE_TYPES: &[&str] = &[
    "aberration", "animal", "beast", "construct", "dragon", "elemental", "fey", "giant", "humanoid",
    "magical_beast", "monstrous_humanoid", "ooze", "outsider", "plant", "shapechanger", "undead", "vermin",
];
const TYPE_FILTERS: [&str; 3] = ["only", "except", "by_type"];
/// abilities.ALIGNMENTS: OpenTemple Alignment.cs:14-22, lower-cased.
const ALIGNMENTS: &[&str] = &[
    "lawful_good", "neutral_good", "chaotic_good", "lawful_neutral", "true_neutral",
    "chaotic_neutral", "lawful_evil", "neutral_evil", "chaotic_evil", "unaligned",
];
/// abilities.EXTRA_FLAGS.
const EXTRA_FLAGS: &[&str] = &["living", "per_multiplier", "drain"];

/// abilities.living: not undead and not a construct (no type: living).
fn living(card: &Value) -> bool {
    card.get("type").map_or(true, |t| !matches!(t["type"].as_str(), Some("undead" | "construct")))
}

/// abilities.DICE: "NdS" with an optional "+M" or "-M".
fn plain_dice(text: &str) -> bool {
    let digits = |t: &str, lo: usize, hi: usize, first_nonzero: bool| {
        (lo..=hi).contains(&t.len())
            && t.bytes().all(|b| b.is_ascii_digit())
            && (!first_nonzero || !t.starts_with('0'))
    };
    let Some((n, rest)) = text.split_once('d') else { return false };
    let (sides, modifier) = match rest.find(['+', '-']) {
        Some(k) => (&rest[..k], Some(&rest[k + 1..])),
        None => (rest, None),
    };
    digits(n, 1, 2, true) && digits(sides, 1, 4, true) && modifier.map_or(true, |m| digits(m, 1, 5, false))
}

/// abilities.aligned_entries (ALIGNED_DICE): the profile's aligned dice,
/// then those the wielder's "aligned_d6.<a>" modifiers grant.
fn aligned_entries(e: &Value, mods: &Value) -> Vec<Value> {
    let mut entries = e.get("aligned_dice").and_then(Value::as_array).cloned().unwrap_or_default();
    if e.get("ray_cl").is_some() || e.get("damage_kind").is_some() || e.get("check_bonus").is_some() {
        return entries;
    }
    for a in ALIGNMENT_COMPONENTS {
        let stat = format!("aligned_d6.{a}");
        let n = mods
            .as_array()
            .into_iter()
            .flatten()
            .filter(|m| m["stat"].as_str() == Some(stat.as_str()))
            .filter_map(|m| m["value"].as_i64())
            .max()
            .unwrap_or(0);
        if n > 0 && !entries.iter().any(|x| x["alignments"] == json!([a])) {
            entries.push(json!({"alignments": [a], "value": format!("{n}d6")}));
        }
    }
    entries
}

/// abilities.ALIGNMENT_COMPONENTS: AlignmentExtensions.cs:33-51.
const ALIGNMENT_COMPONENTS: &[&str] = &["lawful", "chaotic", "good", "evil"];
/// abilities.RESIST and abilities.QUICK_CONTEST_KEYS: a GURPS resisted spell.
const RESIST: [&str; 5] = ["st", "dx", "iq", "ht", "will"];
const QUICK_CONTEST_KEYS: [&str; 9] = ["op", "target", "skill", "modifier", "resist", "resist_modifier", "effects", "max_range",
                                       "resisted_ability"];

/// abilities.gurps_success: (success, critical success) of a 3d6 roll
/// against `target` (GURPS Basic Set 3e revised p. 45 and p. 86).
fn gurps_success(total: i64, target: i64) -> (bool, bool) {
    let success = total <= 4 || (total <= 16 && total <= target);
    let critical = total <= 4 || (total == 5 && target >= 15) || (total == 6 && target >= 16);
    (success, critical)
}

/// abilities.SUBTYPE: a lower-case snake name.
fn subtype_name(v: &Value) -> bool {
    v.as_str().is_some_and(|s| {
        s.chars().next().is_some_and(|c| c.is_ascii_lowercase())
            && s.chars().all(|c| c.is_ascii_lowercase() || c == '_')
    })
}

/// abilities.validate_creature_type.
fn creature_type(v: &Value) -> bool {
    let Some(m) = v.as_object() else { return false };
    let Some(subs) = m.get("subtypes").and_then(Value::as_array) else { return false };
    let mut seen: Vec<&str> = subs.iter().filter_map(Value::as_str).collect();
    seen.sort_unstable();
    seen.dedup();
    m.len() == 2
        && m.get("type").and_then(Value::as_str).is_some_and(|t| CREATURE_TYPES.contains(&t))
        && subs.iter().all(subtype_name)
        && seen.len() == subs.len()
}

/// abilities.validate_alignment.
fn alignment_name(v: &Value) -> bool {
    v.as_str().is_some_and(|a| ALIGNMENTS.contains(&a))
}

/// abilities.validate_type_match.
fn type_match_shape(v: &Value) -> bool {
    let Some(m) = v.as_object() else { return false };
    let list = |k: &str| m.get(k).map_or(Some(&[][..]), |x| x.as_array().map(Vec::as_slice));
    let (Some(types), Some(subs), Some(aligns)) = (list("types"), list("subtypes"), list("alignments")) else {
        return false;
    };
    m.keys().all(|k| k == "types" || k == "subtypes" || k == "alignments")
        && !(types.is_empty() && subs.is_empty() && aligns.is_empty())
        && types.iter().all(|t| t.as_str().is_some_and(|t| CREATURE_TYPES.contains(&t)))
        && subs.iter().all(subtype_name)
        && aligns.iter().all(|a| a.as_str().is_some_and(|a| ALIGNMENT_COMPONENTS.contains(&a)))
}

/// abilities.match_parts: (tests the creature type, tests the alignment).
fn match_parts(m: &Value) -> (bool, bool) {
    let listed = |k: &str| m.get(k).and_then(Value::as_array).is_some_and(|l| !l.is_empty());
    (listed("types") || listed("subtypes"), listed("alignments"))
}

/// abilities.target_matches: every part of the match holds.
fn target_matches(card: &Value, m: &Value) -> bool {
    let (by_type, by_alignment) = match_parts(m);
    let alignment = card.get("alignment").and_then(Value::as_str).unwrap_or("");
    (!by_type || type_matches(&card["type"], m))
        && (!by_alignment
            || alignment.split('_').filter(|x| ALIGNMENT_COMPONENTS.contains(x)).any(|x| {
                m["alignments"].as_array().is_some_and(|l| l.iter().any(|a| a.as_str() == Some(x)))
            }))
}

/// abilities.type_matches: the type is listed, or any subtype is.
fn type_matches(record: &Value, m: &Value) -> bool {
    let listed = |k: &str, x: &Value| m.get(k).and_then(Value::as_array).is_some_and(|l| l.contains(x));
    listed("types", &record["type"])
        || record["subtypes"].as_array().is_some_and(|s| s.iter().any(|x| listed("subtypes", x)))
}

fn reject<T>(why: impl Into<String>) -> R<T> {
    Err(Stop::Rejected(why.into()))
}

/// abilities.TWIN_LINKED_MARGIN: Twin-linked's extra hit at two Degrees.
const TWIN_LINKED_MARGIN: i64 = 4;

fn unsupported<T>(why: impl Into<String>) -> R<T> {
    Err(Stop::Unsupported(why.into()))
}

const STATE_KEYS: [&str; 32] = [
    "format",
    "hearing",
    "heard",
    "zones",
    "fixes",
    "preserve_concealment",
    "reserve_save",
    "delay_stun",
    "decline_cleave",
    "fall_policy",
    "dropped",
    "stun_duration",
    "adaptive",
    "tactics_revision",
    "caution",
    "summons",
    "activity",
    "actors",
    "sheets",
    "units",
    "seed",
    "index",
    "score",
    "initiative",
    "order",
    "winner",
    "escaped",
    "tape",
    "cursor",
    "trace_choices",
    "timeline",
    "held",
];
const CARD_KEYS: &[&str] = &[
    // abilities.Turn.on_fire: a vehicle or fully enclosed armour fights on.
    "enclosed_armour",
    // abilities.Turn.power_field: the parrying weapon has Power Field.
    "power_field_parry",
    // Read by the ported strike, saves, survival and tactics.
    "attributes", "classes", "warblade_features", "natural_limits", "dodge", "repeat", "resistance", "half_damage",
    "effect_immunities", "dex_denial_loss", "stunned_dex_loss", "fatigue_attack_ladder", "survival_pool",
    "lethal_triggers", "save_context", "reactions", "per_swing_power_cap", "free_hand", "displacement_protections",
    // Read only by paths that stay unsupported (concealment, openings,
    // grapple, landing, disarm) or never during combat.
    "audit_feats", "contests", "grapple", "slow_fall_ft", "inventory",
    "passive_feats", "training", "prepared_limit", "feat_selections", "reference_pins", "level",
    "proficiencies", "enhanced_parry", "cp_ledger", "notes", "skill_ranks", "fighter_first_selections",
    "mastery", "combat_reflexes", "native_attributes", "wfb_profile", "cp", "parry_skill", "native_hp", "native_skills",
    "senses",
    // Recorded by the sheet translators (5e, AD&D, 3.5 legacy); no turn reads them.
    "class_level", "stat_mod", "hd", "thac0", "proficiency", "legacy_saves", "edition_data", "basic_move",
    // conversion.RECORD_ONLY provenance; no turn reads them.
    "progression", "source_dc",
    // Read only by abilities.validate, which has already compiled them into rules.
    "features", "parameters", "library", "unparsed", "warblade_preparation",
    "name", "system", "status", "scope", "source", "reviewed", "hp", "max_hp", "ac", "touch",
    "dr", "sr", "defense", "initiative", "bab", "saves", "skills", "abilities", "omitted", "pools",
    "policy", "forms", "initial_form",
    // abilities.dex_ac_term: a cap on Dexterity's AC bonus (D35E maxDexBonus).
    "max_dex", "armor_bonus", "armor_check_penalty", "armor_category", "armor_proficiency", "armor_spell_failure",
    "armor_nonproficiency", "equipped_armour",
    // Copied into the native record by roster.start (abilities.unit).
    "traits",
    // abilities.validate_creature_type; read by the only/except/by_type gate.
    "type",
    // abilities.validate_armour; read by the strike (location armour, pen, Primitive).
    "armour",
    // abilities.validate_alignment; read by the same gate's alignment tests.
    "alignment",
    // abilities DR_BYPASS: what overcomes the card's own DR.
    "dr_bypass",
    // abilities.CHARACTERISTICS: the d100 characteristics a "char.<k>"
    // modifier changes (Strength and Toughness Bonus deltas) and a d100
    // test rolls against (abilities.D100_TEST).
    "characteristics", "unnatural_toughness", "daemonic_toughness", "unnatural_multipliers", "damage_scale",
    // abilities 40K CRITICAL DAMAGE (Turn.forty_k_critical).
    "critical_damage",
    // abilities.Turn.fear_upkeep: 40K Fear (n) and the Battle-Brother's
    // Fear.
    "fear", "battle_brother",
    // abilities.Turn.warp_upkeep: 40K Warp Instability.
    "warp_instability",
    // abilities STUFF_OF_NIGHTMARES.
    "stuff_of_nightmares",
    // abilities BESTIAL.
    "bestial",
    // abilities DAEMONIC_PRESENCE.
    "daemonic_presence",
    // abilities MOB_RULE.
    "mob_rule",
    // roster/terrain: 40K Crawler ignores rough ground.
    "crawler",
    // abilities TOXIC_RETALIATION.
    "toxic_retaliation",
    // roster.Turn.under_ceiling: 40K Hoverer.
    "hover_ceiling",
    // abilities BLOOD FOR THE BLOOD GOD.
    "blood_for_the_blood_god",
    // abilities INCORPOREAL, PHASE.
    "incorporeal",
    "warp_creature",
    // abilities POWER THROUGH PAIN.
    "power_through_pain",
    "non_living",
    // abilities SYNAPSE, INSTINCTIVE BEHAVIOUR.
    "tyranid",
    "synapse",
    "instinct",
    // noncombat.validate_noncombat: out-of-fight records; checked
    // (valid_noncombat) and echoed, never read by a turn.
    "noncombat",
    // abilities.D100_TEST: Fate (or Infamy) points that re-roll failed tests.
    "fate",
    // abilities VULNERABLE and REGENERATION_BYPASS (Turn.typed).
    "vulnerable", "regeneration_bypass",
    // abilities DEATHBLOW: the ability a slain creature strikes with.
    "deathblow",
];
const UNIT_KEYS: &[&str] = &[
    "fire_turn",
    "wrecked",
    "weapon_boon",
    "permanent_hp_loss",
    "prone",
    "holding",
    "held_by",
    "hold_until",
    "expertise",
    "dodge_target",
    "observed",
    "incoming",
    "pressure",
    "saw_idle",
    "power_attack",
    "cleave_used",
    "flat_footed",
    "form",
    "fatigue",
    "committed",
    "native",
    "left",
    "spent",
    "cool",
    // abilities.recharge_after_use: recharge-on-roll abilities awaiting their roll.
    "recharging",
    "mods",
    "swift_debt",
    "reactions",
    "opportunity_max",
    "opportunity_left",
    "opportunity_source",
    "parries",
    "statuses",
    "observed",
    "conceded",
    "turns",
    "dreams",
    "observed_immunity",
    "assessed",
    "dodge_override",
    "ongoing",
    // abilities.Turn.afflict: damage-over-time records.
    "dots",
    // abilities.Turn.fire: a multi-second casting in progress.
    "casting",
    // abilities.Turn.entangle: the entangled condition or a grapple by an effect.
    "entangled",
    "snare",
    // abilities 40K CRITICAL DAMAGE (Turn.critical_upkeep): an open wound.
    "wound_chance",
    // abilities.Turn.fear_upkeep (40K Fear): the highest Fear faced, and the
    // Shock Table result's turn, source and part applied on snapping out.
    "fear_faced", "shock_turn", "shock_source", "shock_after", "warp_pending", "pain_tokens", "pain_fate", "solid", "phased", "hover_mods",
    // abilities.sync_con_hp: the HP offset an active Constitution change applied.
    "con_hp",
    // abilities.sync_tb_dr: the DR offset an active Toughness Bonus change applied.
    "tb_dr",
    // abilities.Turn.d100_roll: Fate points spent on re-rolls.
    "fate_spent",
    // encounter_handoff: a measured partial GURPS regeneration interval.
    "gurps_regeneration_hours",
    // abilities RETEST: failed tests the tester rolls again each turn.
    "cleave_used",
    "miss_reroll_used",
    // abilities REGENERATION_BYPASS: the listed kinds that hurt since the last turn.
    "hurt_kinds",
    // abilities DEATHBLOW: the creature's one Deathblow is spent.
    "deathblow_used",
    "retests",
];
const NATIVE_KEYS: [&str; 25] = [
    "name",
    "ac",
    "dr",
    "defense_skill",
    "defense_value",
    "hp",
    "all_out",
    "multi_threat_count",
    "is_mob",
    "mob_count",
    "mob_starting_count",
    "leader_down",
    "max_hp",
    "no_brain",
    "incapacitated",
    "crippled",
    "no_head",
    "no_neck",
    "own_turns_completed",
    "own_turn_active",
    "critical_expires_after_own_turn",
    "stance",
    "stance_defense_delta",
    "critical_immune",
    "nonlethal",
];
/// abilities.PRECISION_WHEN: the one legal profile precision_when (SRD 3.5
/// sneak attack).
const PRECISION_WHEN: &str = "denied_or_flanked";
const PROFILE_KEYS: &[&str] = &[
    "best_pair", "deceptive", "bypass_electric", "check_bonus", "close_range", "confirm", "contact", "declare",
    "extra_slots", "fatigue_exempt", "flurry_slots", "offsets", "point_blank", "precision", "precision_when", "primary",
    "requires_limb", "riders", "crit_riders", "aligned_dice", "extra_dice", "scale", "paid_slot", "on_hit", "once", "deflectable",
    "only", "except", "by_type", "spell", "drain_temp_hp",
    // abilities KILLING_BLOW and ARMOUR_PIERCING.
    "killing_blow", "armour_piercing",
    // abilities SCALE_VS.
    "scale_vs",
    "op",
    "accuracy",
    "dice",
    "bonus",
    "critical",
    "multiplier",
    "power_category",
    "power_field",
    "damage_kind",
    "cutting_wound",
    "ranged",
    "touch",
    "fury",
    "max_range",
    "shoot_into_melee",
    "precise_shot",
    "ray_cl",
    "nonlethal_packets",
    "ability_terms",
    "pen",
    "primitive",
    "primitive_pen_only",
    // abilities: Force, Holy and Sanctified ignore Daemonic toughness.
    "daemonic_bane",
    // abilities INCORPOREAL.
    "force_weapon",
    "material",
    // abilities WARP_WEAPON.
    "ignore_armour",
    // abilities 40K CRITICAL DAMAGE: the hit's damage type.
    "damage_type",
    "drop_lowest",
    "proven",
    "die_cap",
    "extra_hits",
    "stun_test",
    "snare",
    "toxic",
    "sb_damage",
    // abilities DR_BYPASS: declared DR properties, enhancement, GURPS armor divisor.
    "overcomes",
    "enhancement",
    "armor_divisor",
];
/// abilities.KEYS the kernel turn reads. `requires` is a sheet-time
/// dependency that no turn reads.
const RULE_KEYS: &[&str] = &[
    "time", "effects", "manual", "verbal", "cost", "provokes", "needs_sight", "full_round", "cooldown",
    "recharge", "seconds", "ready_time", "cast_concentration",
    "prepared", "adaptive_use", "deflect", "fatigue", "forms", "free", "held", "holding", "lock_prepared",
    "max_current_hp", "melee_attack_action", "melee_trigger", "opening", "opportunity_exemption",
    "ranged_trigger", "requires_effect", "requires_free", "spoken_command", "stance_change",
    "unless_effect", "weapon_counter", "uses_weapon", "when", "will_only", "save_only", "stride", "additional",
    "needs_status", "blocked_status", "source", "group", "living_self", "requires",
];
/// abilities.TIMES the kernel fires (initial rules are already unit
/// modifiers when the encounter starts).
const RULE_TIMES: &[&str] = &[
    "initial", "targeted", "pre_save", "opponent_end", "main", "swift", "start", "before", "hurt", "miss",
    // abilities FOLLOW_UP and PARRIED (40K Furious Assault and Counter
    // Attack, owner ruling 2026-12-19 (a)): free windows after a melee hit
    // and after a Parry.
    "hit", "parried",
    "save", "end",
];
/// Modifier stats the slice reads (abilities.Turn.mod): turn suppression,
/// accuracy, damage, AC and the active-defense rating.
/// Also the saves, extra attacks, flight speed, phasing, sovereignty and
/// the dodge, confirmation and reaction-silencing modifiers the strike
/// reads; evasion only matters on area saves (refused) and trackless only
/// to tracking; "dr" adds to the DR a strike or physical energy meets.
const MOD_STATS: &[&str] = &[
    "frightened_source",
    "skip", "dazed", "ffg_stunned", "forgo_turn", "accuracy", "bonus", "ac", "defense", "fort", "ref", "will", "extra", "flight",
    "charge_accuracy", "charge_damage", "grapple_defense", "wild_attack", "blind_fighting", "catfall", "natural_healing_rate", "gurps_regeneration_interval", "ambush",
    "phase", "sovereignty", "dodge", "confirm", "silence_reactions", "evasion", "improved_evasion",
    "trackless", "invisible", "str", "dex", "con", "int", "wis", "cha", "str_set", "dex_set", "con_set",
    "int_set", "wis_set", "cha_set", "initiative", "dr", "concealment", "force_field", "field_overload", "field_ranged_only",
    "cannot_be_flanked", "initiative_roll_twice",
    "optical_darkvision", "optical_infravision", "night_visual_spot", "night_visual_vision",
    "sealed_toxin_disease_ht", "olfactory_fright_will",
    "night_visual_percentile", "photon_flash_immune",
    "max_hp", "stun_resist", "frenzied_no_parry", "accuracy.melee", "accuracy.ranged", "stun_immune", "battle_rage", "pinned", "reroll_miss_per_round",
    // abilities.MODS REROLL_MISSES.
    "reroll_misses", "reroll_misses_faster",
    // abilities.MODS SR_MOD and TEMP_HP: spell resistance and temporary hit points.
    "sr", "temp_hp",
    // abilities.MODS DR_BYPASS: the wielder's enhancement against DR.
    "enhancement",
    // abilities.MODS: d100 Fate, Insanity and Corruption points.
    "fate", "insanity", "corruption",
    // abilities.MODS SPEED_MOD: land and fly speed in feet.
    "speed", "speed.fly",
    // abilities 40K CRITICAL DAMAGE (Turn.critical_effect): the
    // "40k.critical" modifiers a Critical Effect leaves.
    "weapon_dropped", "arm_useless", "blinded", "half_actions", "blood_loss", "death_chance",
    "ap_loss.head", "ap_loss.arms", "ap_loss.body", "ap_loss.legs",
];
/// terrain.OBSCURING, OBSCURED_REACH, OBSCURED_CHANCE, SOLID_FOG and
/// SOLID_FOG_SPEED: fog that blocks sight beyond 5 feet and gives 20%
/// concealment within it; solid fog that holds movement to 5 feet.
const OBSCURING: &str = "obscuring";
const OBSCURED_REACH: f64 = 5.0;
const OBSCURED_CHANCE: i64 = 20;
const SOLID_FOG: &str = "solid_fog";
const SOLID_FOG_SPEED: f64 = 5.0;
/// abilities.SKILL_NAMES: the skills a "skill.<name>" modifier may name (D35E's
/// skill labels, casefolded with spaces and parentheses as "_", plus PRC8's
/// Truespeak and Martial Lore). "skill.*" is every skill, "check.<ability>"
/// one ability check and "check.*" every ability check. A roll adds the named
/// stat and the "*" stat (Turn::skill_mod, Turn::check_mod).
const SKILL_NAMES: &[&str] = &[
    "appraise", "autohypnosis", "balance", "bluff", "climb", "concentration", "craft", "decipher_script",
    "diplomacy", "disable_device", "disguise", "escape_artist", "forgery", "gather_information",
    "handle_animal", "heal", "hide", "intimidate", "jump", "knowledge_arcana", "knowledge_dungeoneering",
    "knowledge_engineering", "knowledge_geography", "knowledge_history", "knowledge_local",
    "knowledge_nature", "knowledge_nobility", "knowledge_planes", "knowledge_psionics", "knowledge_religion",
    "listen", "martial_lore", "move_silently", "open_lock", "perform", "profession", "psicraft", "ride",
    "search", "sense_motive", "sleight_of_hand", "speak_languages", "spellcraft", "spot", "survival", "swim",
    "truespeak", "tumble", "use_magic_device", "use_psionic_device", "use_rope",
];
const CHECK_ABILITIES: &[&str] = &["str", "dex", "con", "int", "wis", "cha"];
/// abilities.STACKING_BONUSES: the bonus types that add.
const STACKING_BONUSES: &[&str] = &["untyped", "dodge", "penalty"];

/// The first strike in an ordinary melee profile can end a charge.
pub fn charge_rule(rule: &Value, unit: &Value) -> bool {
    let profile = rule["effects"].as_array()
        .filter(|effects| effects.len() == 1).map(|effects| &effects[0]);
    rule["time"] == json!("main") && profile.is_some_and(|e| {
        e["op"] == json!("profile") && !truthy(&e["ranged"]) && is_int(&e["accuracy"])
            && !truthy(&e["paid_slot"])
    }) && !["cost", "prepared", "manual", "full_round"].iter().any(|k| truthy(&rule[*k]))
        && rule["seconds"].as_i64().unwrap_or(1) == 1
        && unit.get("casting").is_none()
}

/// The modifier stats the slice reads: MOD_STATS, a known skill or ability
/// check. Any other stat is refused as unsupported. The reference refuses an
/// unknown skill or ability name only when a sheet compiles
/// (abilities.validate_effect, roster.start); a turn over a state that
/// already carries one (a unit modifier, or a rule's mod effect) runs on the
/// reference, which never reads it, so the kernel hands such a turn back
/// rather than raising a ValueError the reference would not raise.
fn mod_stat(stat: &str) -> R<()> {
    let spell = |prefix: &str| {
        stat == prefix || stat.strip_prefix(prefix).and_then(|t| t.strip_prefix('.')).is_some_and(|t| SPELL_TAGS.contains(&t))
    };
    let known = MOD_STATS.contains(&stat)
        || stat.strip_prefix("skill.").is_some_and(|n| n == "*" || SKILL_NAMES.contains(&n))
        || stat.strip_prefix("check.").is_some_and(|a| a == "*" || CHECK_ABILITIES.contains(&a))
        || characteristic_of(stat).is_some()
        || TEST_STATS.iter().any(|p| stat.strip_prefix(p).and_then(|t| t.strip_prefix('.')).is_some_and(test_name))
        || SPELL_STATS.iter().any(|p| spell(p))
        || stat.strip_prefix("overcome.").is_some_and(|p| DR_PROPERTIES.contains(&p))
        || stat.strip_prefix("aligned_d6.").is_some_and(|p| ALIGNMENT_COMPONENTS.contains(&p))
        || stat.strip_prefix("resist.").is_some_and(|p| RESIST_ENERGIES.contains(&p));
    if known { Ok(()) } else { unsupported(format!("modifier stat {stat}")) }
}
/// abilities.RESIST_ENERGIES (ENERGY_RESIST_MOD): the energy types a
/// "resist.<type>" modifier names.
const RESIST_ENERGIES: &[&str] = &["acid", "cold", "electricity", "fire", "sonic"];
/// abilities.SPELL_STATS: a caster's modifiers to the save DC and to the
/// caster level check against spell resistance of effects that carry
/// "spell" tags; "<stat>.<tag>" applies to effects with that tag.
const SPELL_STATS: &[&str] = &["spell_dc", "spell_penetration"];
/// abilities.SPELL_TAGS: class of magic, schools, disciplines, subschools
/// and descriptors.
pub(crate) const SPELL_TAGS: &[&str] = &[
    "arcane", "divine", "psionic", "abjuration", "conjuration", "divination", "enchantment", "evocation",
    "illusion", "necromancy", "transmutation", "universal", "clairsentience", "metacreativity", "psychokinesis",
    "psychometabolism", "psychoportation", "telepathy", "calling", "creation", "healing", "summoning",
    "teleportation", "scrying", "charm", "compulsion", "figment", "glamer", "pattern", "phantasm", "shadow",
    "acid", "air", "chaotic", "cold", "darkness", "death", "earth", "electricity", "evil", "fear", "fire",
    "force", "good", "language_dependent", "lawful", "light", "mind_affecting", "sonic", "water",
];
/// abilities.ABILITIES: scores an ability modifier changes.
const ABILITIES: [&str; 6] = ["str", "dex", "con", "int", "wis", "cha"];
/// abilities.MISSING_SCORE.
const MISSING_SCORE: &str = "missing base score";

/// abilities.score_modifier (D35E entity.js:2999-3002).
fn score_modifier(score: i64) -> i64 {
    (score - 10).div_euclid(2).max(-5)
}
/// abilities.ability_rows: the add and replace records of one score.
fn ability_rows<'a>(mods: &'a Value, k: &str) -> Vec<&'a Value> {
    let set = format!("{k}_set");
    mods.as_array()
        .into_iter()
        .flatten()
        .filter(|m| m["stat"].as_str().is_some_and(|s| s == k || s == set))
        .collect()
}
/// abilities.base_score: never a default of 10.
fn base_score(card: &Value, k: &str) -> R<i64> {
    match card.get("attributes").and_then(|a| a.get(k)) {
        Some(v) if is_int(v) => Ok(v.as_i64().unwrap_or(0)),
        _ => reject(MISSING_SCORE),
    }
}
/// abilities.effective_score: the highest replacement, else the base, plus
/// the added changes consolidated by bonus type (mod_total).
fn effective_score(card: &Value, mods: &Value, k: &str) -> R<i64> {
    let rows = ability_rows(mods, k);
    let base = base_score(card, k)?;
    let set = format!("{k}_set");
    let sets = rows.iter().filter(|m| m["stat"] == json!(set)).filter_map(|m| m["value"].as_i64()).max();
    let added = mod_total(rows.into_iter().filter(|m| m["stat"] == json!(k)));
    Ok(sets.unwrap_or(base) + added)
}
/// abilities.mod_total: active modifiers to one stat, consolidated by
/// bonus type the way D35E's _parseChange does (entity.js:338-346):
/// untyped, dodge and penalty add; any other type ("<type>" or
/// "<type>/<pool>") keeps its highest bonus and its lowest penalty.
fn mod_total<'a>(mods: impl Iterator<Item = &'a Value>) -> i64 {
    let mut plain = 0;
    let mut typed: Vec<(&str, i64, i64)> = Vec::new();
    for m in mods {
        let value = m["value"].as_i64().unwrap_or(0);
        let kind = m.get("bonus").and_then(Value::as_str).unwrap_or("untyped");
        if STACKING_BONUSES.contains(&kind.split('/').next().unwrap_or("")) {
            plain += value;
        } else if let Some(t) = typed.iter_mut().find(|t| t.0 == kind) {
            t.1 = t.1.max(value);
            t.2 = t.2.min(value);
        } else {
            typed.push((kind, value.max(0), value.min(0)));
        }
    }
    plain + typed.iter().map(|t| t.1 + t.2).sum::<i64>()
}
/// mod_total over feet (SPEED_MOD): the same consolidation with a haste row
/// whose value may be fractional (a mobility speed of 22.5 ft.).
fn feet_total(rows: &[(f64, &str)]) -> f64 {
    let mut plain = 0.0;
    let mut typed: Vec<(&str, f64, f64)> = Vec::new();
    for &(value, kind) in rows {
        if STACKING_BONUSES.contains(&kind.split('/').next().unwrap_or("")) {
            plain += value;
        } else if let Some(t) = typed.iter_mut().find(|t| t.0 == kind) {
            t.1 = t.1.max(value);
            t.2 = t.2.min(value);
        } else {
            typed.push((kind, value.max(0.0), value.min(0.0)));
        }
    }
    plain + typed.iter().map(|t| t.1 + t.2).sum::<f64>()
}
/// abilities.land_speed (SPEED_MOD): the land speed after "speed" modifiers
/// and, with `haste`, haste's extra speed as an enhancement bonus of up to
/// +30 ft. (not more than the base). None: no modifier applies.
fn land_speed(speed: f64, mods: &[Value], haste: bool) -> Option<f64> {
    let mut rows: Vec<(f64, &str)> = mods
        .iter()
        .filter(|m| m["stat"] == json!("speed"))
        .map(|m| (m["value"].as_f64().unwrap_or(0.0), m.get("bonus").and_then(Value::as_str).unwrap_or("untyped")))
        .collect();
    if haste && mods.iter().any(|m| m["group"] == json!("haste.extra")) {
        rows.push((speed.min(30.0), "enhancement"));
    }
    if rows.is_empty() { None } else { Some((speed + feet_total(&rows)).max(0.0)) }
}
/// fight.approach's land speed: the form's mobility speed, else the actor's
/// (30 when it has none), after speed modifiers and haste (land_speed).
pub fn approach_speed(state: &Value, i: usize) -> f64 {
    let x = &state["actors"][i];
    let form = state["units"][i]["form"].as_str().unwrap_or("");
    let base = x
        .get("mobility")
        .and_then(|m| m.get(form))
        .and_then(|m| m.get("speed"))
        .or(x.get("speed"))
        .and_then(Value::as_f64)
        .unwrap_or(30.0);
    let mods = state["units"][i]["mods"].as_array().cloned().unwrap_or_default();
    land_speed(base, &mods, true).unwrap_or(base)
}
/// abilities.fly_speed (SPEED_MOD): a fly speed after "speed.fly" modifiers;
/// a creature without one gains none.
fn fly_speed(fly: f64, mods: &[Value]) -> f64 {
    let rows: Vec<(f64, &str)> = mods
        .iter()
        .filter(|m| m["stat"] == json!("speed.fly"))
        .map(|m| (m["value"].as_f64().unwrap_or(0.0), m.get("bonus").and_then(Value::as_str).unwrap_or("untyped")))
        .collect();
    if rows.is_empty() || fly == 0.0 { fly } else { (fly + feet_total(&rows)).max(0.0) }
}
/// abilities.DR_PROPERTIES and ENHANCEMENT_OVERCOMES (DR_BYPASS, owner
/// ruling 2026-12-09): what a 3.5 strike can carry to overcome DR, and the
/// properties an enhancement bonus counts as.
const DR_PROPERTIES: &[&str] = &[
    "magic", "adamantine", "cold_iron", "silver", "good", "evil", "lawful", "chaotic", "epic", "bludgeoning",
    "piercing", "slashing",
];
const ENHANCEMENT_OVERCOMES: &[(i64, &[&str])] = &[
    (1, &["magic"]),
    (3, &["cold_iron", "silver"]),
    (4, &["adamantine"]),
    (5, &["good", "evil", "lawful", "chaotic"]),
    (6, &["epic"]),
];
/// abilities.dr_label: alternatives of property sets; empty when nothing
/// overcomes the DR ("—"). None for a label the reference refuses.
fn dr_label(label: &str) -> Option<Vec<Vec<String>>> {
    let text = label.trim().to_lowercase();
    if text.is_empty() {
        return None;
    }
    if ["-", "\u{2014}", "\u{2013}"].contains(&text.as_str()) {
        return Some(Vec::new());
    }
    let cleaned = text.replace(['-', '_'], " ");
    let mut alts: Vec<Vec<String>> = vec![Vec::new()];
    let mut word: Vec<&str> = Vec::new();
    let close = |word: &mut Vec<&str>, conj: &mut Vec<String>| -> Option<()> {
        let token = word.join("_");
        word.clear();
        if !DR_PROPERTIES.contains(&token.as_str()) {
            return None;
        }
        conj.push(token);
        Some(())
    };
    for w in cleaned.split_whitespace() {
        match w {
            "or" => {
                close(&mut word, alts.last_mut()?)?;
                alts.push(Vec::new());
            }
            "and" => close(&mut word, alts.last_mut()?)?,
            _ => word.push(w),
        }
    }
    close(&mut word, alts.last_mut()?)?;
    Some(alts)
}
/// abilities.dr_overcome.
fn dr_overcome(label: &str, props: &[String]) -> R<bool> {
    match dr_label(label) {
        Some(alts) => Ok(alts.iter().any(|alt| alt.iter().all(|p| props.contains(p)))),
        None => unsupported("DR bypass label"),
    }
}
/// abilities.strike_properties: the profile's "overcomes", the wielder's
/// "overcome.<p>" modifiers and the enhancement's properties, sorted.
fn strike_properties(e: &Value, mods: &Value) -> Vec<String> {
    let mut props: Vec<String> = e
        .get("overcomes")
        .and_then(Value::as_array)
        .into_iter()
        .flatten()
        .filter_map(|p| p.as_str().map(String::from))
        .collect();
    let rows = mods.as_array().map(Vec::as_slice).unwrap_or(&[]);
    for m in rows {
        if let Some(p) = m["stat"].as_str().and_then(|s| s.strip_prefix("overcome.")) {
            if m["value"].as_i64().unwrap_or(0) > 0 {
                props.push(p.to_string());
            }
        }
    }
    let own = e.get("enhancement").and_then(Value::as_i64).unwrap_or(0);
    let level = own.max(mod_total(rows.iter().filter(|m| m["stat"] == json!("enhancement"))));
    for (floor, gained) in ENHANCEMENT_OVERCOMES {
        if level >= *floor {
            props.extend(gained.iter().map(|p| p.to_string()));
        }
    }
    props.sort();
    props.dedup();
    props
}
/// abilities.divide_dr: a GURPS armor divisor (Basic Set p. B378).
fn divide_dr(dr: i64, divisor: Option<&Value>) -> i64 {
    let Some(d) = divisor else { return dr };
    if let Some(n) = d.as_i64() {
        return (dr.div_euclid(n)).max(0);
    }
    let multiplier = match d.as_f64() {
        Some(x) if (x - 0.5).abs() < 1e-9 => 2,
        Some(x) if (x - 0.2).abs() < 1e-9 => 5,
        _ => 10,
    };
    dr.max(1) * multiplier
}
/// abilities.ARMOR_DIVISORS.
fn valid_divisor(d: &Value) -> bool {
    match d {
        Value::Number(n) if n.is_i64() => [2, 3, 5, 10, 100].contains(&n.as_i64().unwrap_or(0)),
        Value::Number(n) => n.as_f64().is_some_and(|x| [0.5, 0.2, 0.1].contains(&x)),
        _ => false,
    }
}
/// abilities.dex_stand_in: the Dexterity modifier a card without a
/// Dexterity score carries in its initiative.
fn dex_stand_in(card: &Value) -> Option<i64> {
    if card.get("attributes").and_then(|a| a.get("dex")).is_some_and(is_int) {
        return None;
    }
    card.get("initiative").filter(|x| is_int(x)).and_then(Value::as_i64)
}
/// abilities.score_modifiers: (base, current) modifier of ability k; a card
/// without a Dexterity score stands in its initiative, moved only by even
/// Dexterity additions.
fn score_modifiers(card: &Value, mods: &Value, k: &str) -> R<(i64, i64)> {
    if k == "dex" && !card.get("attributes").and_then(|a| a.get("dex")).is_some_and(is_int) {
        let rows = ability_rows(mods, k);
        let plain = rows.iter().all(|m| m["stat"] == json!(k));
        let total = mod_total(rows.into_iter().filter(|m| m["stat"] == json!(k)));
        return match dex_stand_in(card) {
            Some(base) if plain && total.rem_euclid(2) == 0 => Ok((base, (base + total.div_euclid(2)).max(-5))),
            _ => reject(MISSING_SCORE),
        };
    }
    Ok((score_modifier(base_score(card, k)?), score_modifier(effective_score(card, mods, k)?)))
}
/// abilities.ability_delta (D35E entity.js:3004 modDiffs).
fn ability_delta(card: &Value, mods: &Value, k: &str) -> R<i64> {
    if ability_rows(mods, k).is_empty() {
        return Ok(0);
    }
    let (base, now) = score_modifiers(card, mods, k)?;
    Ok(now - base)
}
fn card_hd(card: &Value) -> R<i64> {
    match card.get("hd") {
        Some(v) if is_int(v) && v.as_i64().is_some_and(|h| h >= 0) => Ok(v.as_i64().unwrap_or(0)),
        _ => reject(MISSING_SCORE),
    }
}
/// abilities.con_hp (D35E entity.js:776-779) + max_hp bonuses. A lowered
/// Constitution never takes the maximum below 1 hit point per Hit Die (SRD
/// Ability Score Loss); base_max is the maximum without either term.
fn con_hp(card: &Value, mods: &Value, base_max: i64) -> R<i64> {
    let hp_mod = mod_total(
        mods.as_array()
            .into_iter()
            .flatten()
            .filter(|m| m.get("stat").and_then(Value::as_str) == Some("max_hp")),
    );
    if ability_rows(mods, "con").is_empty() {
        return Ok(hp_mod);
    }
    let hd = card_hd(card)?;
    let mut con = ability_delta(card, mods, "con")? * hd;
    if con < 0 {
        con = con.max((hd - (base_max + hp_mod)).min(0));
    }
    Ok(con + hp_mod)
}
/// abilities.zero_scores (ABILITY_ZERO): the scores ability damage or drain
/// has brought to 0 or less; a score without a loss record is never 0 here.
fn zero_scores(card: &Value, mods: &Value) -> Vec<&'static str> {
    let lost = |k: &str| {
        mods.as_array().is_some_and(|ms| {
            ms.iter().any(|m| {
                m["group"].as_str().and_then(|g| g.split_once('.')).is_some_and(|(kind, score)| {
                    score == k && matches!(kind, "ability_damage" | "ability_drain")
                })
            })
        })
    };
    ABILITIES
        .iter()
        .copied()
        .filter(|k| lost(k) && effective_score(card, mods, k).is_ok_and(|x| x <= 0))
        .collect()
}
/// abilities.heals_loss: whether an ability_heal effect has a loss record
/// to heal in these modifiers.
fn heals_loss(e: &Value, mods: &Value) -> bool {
    let ability = e.get("ability").and_then(Value::as_str).unwrap_or("");
    let drain = e.get("drain").is_some_and(truthy);
    let names: Vec<&str> = if ability == "all" { ABILITIES.to_vec() } else { vec![ability] };
    names.iter().any(|k| {
        [false, true].iter().filter(|d| drain || !**d).any(|d| {
            let group = loss_group(k, *d);
            mods.as_array().is_some_and(|ms| ms.iter().any(|m| m["group"] == json!(group)))
        })
    })
}
/// abilities.loss_immunity (ABILITY_IMMUNE): why this card takes no damage
/// (or drain) to score k, if it takes none.
fn loss_immunity(card: &Value, k: &str, drain: bool) -> Option<&'static str> {
    let listed = |field: &str, name: &str| {
        card.get(field).and_then(Value::as_array).is_some_and(|l| l.iter().any(|x| x.as_str() == Some(name)))
    };
    if listed("effect_immunities", if drain { "ability_drain" } else { "ability_damage" }) {
        return Some("immune");
    }
    let mut score = k.to_string();
    if let Some(first) = score.get_mut(0..1) {
        first.make_ascii_uppercase();
    }
    if listed("omitted", &format!("no {score} score (nonability)")) {
        return Some("nonability");
    }
    match card.get("type").and_then(|t| t.get("type")).and_then(Value::as_str) {
        Some("construct") => Some("construct"),
        Some("undead") if drain || matches!(k, "str" | "dex" | "con") => Some("undead"),
        _ => None,
    }
}
/// abilities.loss_group (ABILITY_DAMAGE).
fn loss_group(k: &str, drain: bool) -> String {
    format!("{}.{k}", if drain { "ability_drain" } else { "ability_damage" })
}
/// abilities.check_ability_mod.
fn check_ability_mod(card: &Value, stat: &str) -> R<()> {
    let k = stat.strip_suffix("_set").unwrap_or(stat);
    if ABILITIES.contains(&k) {
        base_score(card, k)?;
        if k == "con" {
            card_hd(card)?;
        }
    }
    if let Some(k) = characteristic_of(stat) {
        base_characteristic(card, k)?;
    }
    Ok(())
}
/// abilities.CHARACTERISTICS: WFRP 2e / 40K Roleplay d100 characteristics
/// (40K Roleplay's Perception among them).
const CHARACTERISTICS: [&str; 9] = ["ws", "bs", "s", "t", "ag", "int", "per", "wp", "fel"];
/// abilities.TEST_STATS: d100 test modifiers, free re-rolls and passes.
const TEST_STATS: [&str; 3] = ["test", "test_reroll", "test_pass"];
/// abilities.TEST_NAME: [a-z][a-z_]*.
fn test_name(t: &str) -> bool {
    let b = t.as_bytes();
    !b.is_empty() && b[0].is_ascii_lowercase() && b.iter().all(|c| c.is_ascii_lowercase() || *c == b'_')
}
/// abilities.validate_test's kind: a test name that is no characteristic and not "all".
fn test_kind(v: &Value) -> bool {
    v.as_str().is_some_and(|k| test_name(k) && !CHARACTERISTICS.contains(&k) && k != "all")
}
/// abilities.degrees_of: (success, Degrees) of a d100 roll against a target.
fn degrees_of(style: &str, target: i64, roll: i64, fail_on: i64) -> (bool, i64) {
    let success = roll <= target && roll < fail_on;
    let margin = if success { target - roll } else { (roll - target).max(0) };
    (success, margin.div_euclid(10) + i64::from(style == "plus_one"))
}
/// abilities.tier: the tier with the highest min the degrees reach.
fn tier(tiers: Option<&Value>, degrees: i64) -> Vec<Value> {
    let mut chosen = Vec::new();
    for t in tiers.and_then(Value::as_array).into_iter().flatten() {
        if t["min"].as_i64().is_some_and(|m| degrees >= m) {
            chosen = t["effects"].as_array().cloned().unwrap_or_default();
        }
    }
    chosen
}
/// abilities.validate_tiers: ascending mins 0..100, each with effects.
fn tiers_ok(v: &Value) -> bool {
    let Some(list) = v.as_array().filter(|l| !l.is_empty()) else { return false };
    let mut last = -1;
    for t in list {
        let Some(t) = t.as_object() else { return false };
        let min = t.get("min").filter(|m| is_int(m)).and_then(Value::as_i64);
        if t.len() != 2 || !min.is_some_and(|m| m > last && m <= 100)
            || !t.get("effects").and_then(Value::as_array).is_some_and(|l| !l.is_empty()) {
            return false;
        }
        last = min.unwrap_or(-1);
    }
    true
}
/// abilities.MISSING_CHARACTERISTIC.
const MISSING_CHARACTERISTIC: &str = "missing base characteristic";
/// abilities.TEST_SAVE and TEST_SAVE_DC: a creature with no 40K
/// characteristics answers a 40K test of T, Ag or WP as a d20 save against
/// DC 15, +2 on the d20 per +10 (the owner's translator table).
const TEST_SAVE_DC: i64 = 15;
/// abilities PINNED_ACCURACY: -20 BS on the d20.
const PINNED_ACCURACY: i64 = -4;
/// abilities 40K CRITICAL DAMAGE (Turn.forty_k_critical): the Deathwatch
/// Critical Effect tables by damage type, the hit locations they read, the
/// armour location of each table, and the Damage multiplier of 40K dice.
const CRITICAL_TYPES: [&str; 4] = ["energy", "explosive", "impact", "rending"];
fn critical_location(location: &str) -> Option<&'static str> {
    match location {
        "head" => Some("head"),
        "arms" | "arm" => Some("arm"),
        "body" => Some("body"),
        "legs" | "leg" => Some("leg"),
        _ => None,
    }
}
fn critical_armour(location: &str) -> &'static str {
    match location {
        "head" => "head",
        "arm" => "arms",
        "leg" => "legs",
        _ => "body",
    }
}
const CRITICAL_DAMAGE_SCALE: i64 = 2;
/// abilities.test_modifier_d20: a d100 test modifier on a d20 attack, 2 per 10.
fn test_modifier_d20(percent: i64) -> i64 {
    (percent * 2).div_euclid(10)
}
/// abilities.vehicle_critical_table: reference/wh40k_vehicle_critical.json
/// "rows" (DEATHWATCH Rites of Battle p. 170, Table 4-2), results 1-10.
fn vehicle_critical_table() -> &'static Value {
    static TABLE: std::sync::OnceLock<Value> = std::sync::OnceLock::new();
    TABLE.get_or_init(|| {
        let all: Value = serde_json::from_str(include_str!("../../reference/wh40k_vehicle_critical.json"))
            .expect("the Vehicle Critical Hit Chart parses");
        all["rows"].clone()
    })
}
/// abilities.nightmare_bane: a psychic power's hit or a force, holy or
/// sanctified weapon lifts The Stuff of Nightmares.
fn nightmare_bane(e: &Value) -> bool {
    truthy(&e["ffg_hit"]["psychic"]) || truthy(&e["daemonic_bane"])
}
/// abilities.fear_modifier: Table 9-6 0/-10/-20/-30 for Fear 1-4; Fear 5
/// -50 (The Jericho Reach, the Hierophant), 10 more each degree past it.
fn fear_modifier(rating: i64) -> i64 {
    match rating {
        1 => 0,
        2 => -10,
        3 => -20,
        4 => -30,
        n => -50 - 10 * (n - 5),
    }
}
/// abilities.shock_table: reference/wh40k_shock_table.json "rows" (40K
/// Fear, DEATHWATCH core Table 9-7 The Shock Table).
fn shock_table() -> &'static Value {
    static TABLE: std::sync::OnceLock<Value> = std::sync::OnceLock::new();
    TABLE.get_or_init(|| {
        let all: Value = serde_json::from_str(include_str!("../../reference/wh40k_shock_table.json"))
            .expect("the Shock Table parses");
        all["rows"].clone()
    })
}
/// abilities.critical_table: reference/wh40k_critical_effects.json "tables".
fn critical_table() -> &'static Value {
    static TABLE: std::sync::OnceLock<Value> = std::sync::OnceLock::new();
    TABLE.get_or_init(|| {
        let all: Value = serde_json::from_str(include_str!("../../reference/wh40k_critical_effects.json"))
            .expect("the Critical Effect tables parse");
        all["tables"].clone()
    })
}
fn test_save(k: &str) -> Option<&'static str> {
    match k {
        "t" => Some("fort"),
        "ag" => Some("ref"),
        "wp" => Some("will"),
        _ => None,
    }
}
/// abilities.characteristic_of: the characteristic a "char.<k>",
/// "char.sb" or "char.tb" stat changes.
fn characteristic_of(stat: &str) -> Option<&str> {
    match stat.strip_prefix("char.")? {
        "sb" => Some("s"),
        "tb" => Some("t"),
        k => CHARACTERISTICS.contains(&k).then_some(k),
    }
}
/// abilities.base_characteristic: never a default.
fn base_characteristic(card: &Value, k: &str) -> R<i64> {
    match card.get("characteristics").and_then(|c| c.get(k)) {
        Some(v) if is_int(v) => Ok(v.as_i64().unwrap_or(0)),
        _ => reject(MISSING_CHARACTERISTIC),
    }
}
/// abilities.characteristic_bonus_delta: the change of the tens digit
/// (vendor/deathwatch-foundry apostate-paragon.json:134) plus the changes
/// to the bonus itself.
fn characteristic_bonus_delta(card: &Value, mods: &Value, k: &str) -> R<i64> {
    let rows = |stat: String| -> Vec<&Value> {
        mods.as_array().into_iter().flatten().filter(|m| m["stat"] == json!(stat)).collect()
    };
    let value = rows(format!("char.{k}"));
    let bonus = rows(format!("char.{k}b"));
    if value.is_empty() && bonus.is_empty() {
        return Ok(0);
    }
    let base = base_characteristic(card, k)?;
    // abilities.characteristic_bonus_delta: neither the characteristic nor
    // its bonus goes below 0.
    let total = base + mod_total(value.into_iter());
    // abilities UNNATURAL_MULTIPLIERS: an Unnatural (xN) trait multiplies the tens digit.
    let times = card["unnatural_multipliers"][k].as_i64().unwrap_or(1);
    let now = total.div_euclid(10) * times + mod_total(bonus.into_iter());
    if total < 0 || now < 0 {
        return reject("characteristic below 0");
    }
    Ok(now - base.div_euclid(10) * times)
}
/// abilities.dex_ac_term (D35E entity.js:1991-2003).
fn dex_ac_term(card: &Value, modifier: i64, denied: bool) -> i64 {
    if denied {
        return modifier.min(0);
    }
    match card.get("max_dex").and_then(Value::as_i64) {
        Some(cap) => modifier.min(cap),
        None => modifier,
    }
}
/// abilities.dex_ac_delta.
fn dex_ac_delta(card: &Value, mods: &Value, denied: bool) -> R<i64> {
    if ability_rows(mods, "dex").is_empty() {
        return Ok(0);
    }
    let (base, now) = score_modifiers(card, mods, "dex")?;
    Ok(dex_ac_term(card, now, denied) - dex_ac_term(card, base, denied))
}
/// abilities.ability_damage (D35E module/item/entity.js:2616-2619).
fn ability_damage(modifier: i64, halves: i64) -> i64 {
    if modifier < 0 { modifier } else { (modifier * halves).div_euclid(2) }
}
/// Keys of an active form the slice reads (abilities.Turn.form).
const FORM_KEYS: &[&str] = &[
    "recovery", "defense", "critical_immune", "dodge", "repeat", "spare_defense", "phase", "unbalanced",
    "limb", "lost", "free_hand", "protected", "auto", "choices", "grips", "switch_hp", "item",
    "item_source", "draw_action", "draw_source", "stow_action", "stow_source", "switch_main",
];
/// skill_check.ACTIONS_TABLE rows whose provokes_aoo is True, in table order
/// (tests/test_native_summons_roster.py keeps this list equal to the table).
const PROVOKING: [&str; 30] = [
    "attack (ranged)",
    "attack (unarmed)",
    CASTING,
    "control a frightened mount",
    "coup de grace attack",
    "disarm foe",
    "drink a potion",
    "escape from entanglement",
    "full attack (ranged)",
    "full attack (unarmed)",
    "light a torch with flint and steel",
    "light a torch with a tindertwig",
    "load light or hand crossbow",
    "load a heavy or repeating crossbow",
    "lock or unlock a weapon in a locked gauntlet",
    "mount a creature or dismount",
    "move a heavy object",
    "move more than 5 feet",
    "pick up an item",
    "prepare oil for throwing",
    "read a scroll",
    "retrieve a stowed item",
    "run",
    "sheathe a weapon",
    "stabilize a dying creature (using heal skill)",
    "stand up from prone",
    "stow item",
    "sunder a weapon (attack)",
    "use spell-like ability",
    "use touch spell on up to six allies",
];
/// skill_check.ACTIONS_TABLE rows whose provokes_aoo is "varies": they
/// provoke only as a conditional action (one with an opportunity_exemption
/// the actor lacks the receipt for).
const PROVOKING_VARIES: [&str; 1] = ["grapple foe (grab, grapple, damage, or pin)"];
const CASTING: &str = "cast a spell (1 action casting time)";
/// The one key of skill_check.ACTIONS_TABLE that is not an action row.
const TABLE_NOTE: &str = "_source";
/// roster.Turn.provoke_threats: a failed Tumble through an enemy's space.
const PASSAGE: &str = "failed occupied Tumble";
/// skill_check.TUMBLE_DCS["source"].
const TUMBLE_SOURCE: &str = "PH p.85";
/// roster.SENSING_SOURCE.
const SENSING_SOURCE: &str = "DMG 3.5 p.296 Invisibility; receipts in scripts/sensing_pins.json";
/// sensing.SOURCE: the SRD sensing rules, cited by Listen checks and senses
/// that name no source of their own.
const SRD_SENSING_SOURCE: &str = "SRD 3.5 Special Abilities and Conditions; receipts in scripts/srd_sensing_pins.json";
/// sensing.PUBLISHED: the senses the SRD defines.
const PUBLISHED_SENSES: [&str; 4] = ["blindsight", "blindsense", "tremorsense", "scent"];
/// sensing.OBSTACLES: Listen DC modifiers for obstacles crossed.
const LISTEN_OBSTACLES: [(&str, i64); 2] = [("door", 5), ("stone wall", 15)];
/// sensing.PINPOINT_MARGIN, sensing.SCENT_PINPOINT and sensing.DISTANCE_STEP.
const PINPOINT_MARGIN: i64 = 20;
const SCENT_PINPOINT: f64 = 5.0;
const LISTEN_DISTANCE_STEP: f64 = 10.0;
/// skill_check.ACTIONS_TABLE["_source"].
const ACTION_SOURCE: &str = "PH p.133-160";
const ACTOR_KEYS: [&str; 45] =
    ["invisible", "perceived", "sight", "occupied_half", "audible", "known", "senses", "true_sight", "regeneration", "regen_start", "shared_hp", "shared_pools", "arrival", "exit", "fly", "lethal_bindings", "disarm_profiles", "disarm_size", "counter_disarm", "languages", "living", "darkvision", "shadow_step", "dodge_target", "omitted_lethal_triggers", "fields", "thermal_signature",
     "mobility", "ranges", "requires_ground", "tumble", "reach", "id", "team", "position", "speed", "spells", "standard", "opportunity", "flat_footed", "summoned_by", "sheet", "dodge_override", "sustain", "plane"];
/// Every declaration key the roster accepts (roster.py `run`).
const DECLARATIONS: [&str; 25] = [
    "charge",
    "toward",
    "stride",
    "path",
    "retrieve",
    "shadow",
    "target",
    "move",
    "exit",
    "form",
    "main",
    "swift",
    "ready",
    "dodge_target",
    "flanking",
    "power_attack",
    "expertise",
    "purge_group",
    "withdraw",
    "tumble",
    "tumble_order",
    "accelerated_tumble",
    "drop_item",
    "note_scent",
    "escape_snare",
];
const SUPPORTED_DECLARATIONS: [&str; 25] = [
    "charge", "note_scent", "escape_snare",
    "toward", "shadow", "stride", "exit", "main", "swift", "target", "power_attack", "expertise", "move", "path", "ready", "withdraw", "tumble",
    "tumble_order", "accelerated_tumble", "form", "drop_item", "retrieve", "purge_group", "dodge_target", "flanking",
];
/// abilities.action_evidence("drop an item"): the pinned action-table row's receipt.
const DROP_EVIDENCE: (&str, &str) = ("drop an item", "b3f0532d879c6ee8c17a65b489f6c8322597ae0660e3315731cadc0c85c79253");
const SEVERITY: [&str; 4] = [
    "Light — no lasting effect, GM narrates the graze",
    "Serious — bleeding/penalty, GM narrates the wound",
    "Critical — apply the location consequence",
    "Lethal — instant severe consequence (Strike to Injure escalation)",
];

/// Python `repr`, for error text that must match the reference byte for byte.
fn py_repr(v: &Value) -> String {
    match v {
        Value::Null => "None".into(),
        Value::Bool(b) => (if *b { "True" } else { "False" }).into(),
        Value::Number(n) => match n.as_f64() {
            Some(f) if n.is_f64() => py_float(f),
            _ => n.to_string(),
        },
        Value::String(s) => py_str_repr(s),
        Value::Array(a) => format!("[{}]", a.iter().map(py_repr).collect::<Vec<_>>().join(", ")),
        Value::Object(m) => format!(
            "{{{}}}",
            m.iter()
                .map(|(k, v)| format!("{}: {}", py_str_repr(k), py_repr(v)))
                .collect::<Vec<_>>()
                .join(", ")
        ),
    }
}

/// Python `repr(float)`: the shortest round-trip digits, fixed notation
/// while the decimal point falls within 16 digits, else `1e+16` / `1.5e-05`.
fn py_float(f: f64) -> String {
    if f.is_nan() {
        return "nan".into();
    }
    if f.is_infinite() {
        return (if f < 0.0 { "-inf" } else { "inf" }).into();
    }
    let sign = if f.is_sign_negative() { "-" } else { "" };
    // Rust's `{:e}` prints the same shortest round-trip digits as CPython.
    let sci = format!("{:e}", f.abs());
    let (mantissa, exp) = sci.split_once('e').unwrap_or((&sci, "0"));
    let digits: String = mantissa.chars().filter(|c| *c != '.').collect();
    let exp: i32 = exp.parse().unwrap_or(0);
    if digits == "0" {
        return format!("{sign}0.0");
    }
    let decpt = exp + 1;
    if -4 < decpt && decpt <= 16 {
        let body = if decpt <= 0 {
            format!("0.{}{}", "0".repeat((-decpt) as usize), digits)
        } else if decpt as usize >= digits.len() {
            format!("{}{}.0", digits, "0".repeat(decpt as usize - digits.len()))
        } else {
            format!("{}.{}", &digits[..decpt as usize], &digits[decpt as usize..])
        };
        format!("{sign}{body}")
    } else {
        let head = if digits.len() > 1 { format!("{}.{}", &digits[..1], &digits[1..]) } else { digits };
        let e = decpt - 1;
        format!("{sign}{head}e{}{:02}", if e < 0 { '-' } else { '+' }, e.abs())
    }
}

/// Python `repr(str)`: single quotes unless the text holds a single quote
/// and no double quote; backslash, the quote and control characters escaped.
fn py_str_repr(s: &str) -> String {
    let q = if s.contains('\'') && !s.contains('"') { '"' } else { '\'' };
    let mut out = String::with_capacity(s.len() + 2);
    out.push(q);
    for c in s.chars() {
        match c {
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if c == q => {
                out.push('\\');
                out.push(c);
            }
            c if (c as u32) < 0x20 || (0x7f..0xa0).contains(&(c as u32)) => {
                out.push_str(&format!("\\x{:02x}", c as u32))
            }
            c => out.push(c),
        }
    }
    out.push(q);
    out
}

/// Python `str`.
fn py_str(v: &Value) -> String {
    match v {
        Value::String(s) => s.clone(),
        _ => py_repr(v),
    }
}

/// Python's `round(x, 3)` for a float: the exact binary value rounded to
/// three places, ties to even (Rust's fixed-precision formatting does the
/// same), read back as the nearest float.
fn py_round3(x: f64) -> f64 {
    format!("{x:.3}").parse().unwrap_or(x)
}

/// Python's float floor division `a // b` (CPython float_floor_div).
fn py_floordiv(a: f64, b: f64) -> f64 {
    let m = a % b;
    let mut div = (a - m) / b;
    if m != 0.0 && ((b < 0.0) != (m < 0.0)) {
        div -= 1.0;
    }
    if div != 0.0 {
        let mut f = div.floor();
        if div - f > 0.5 {
            f += 1.0;
        }
        f
    } else {
        0.0f64.copysign(a / b)
    }
}

/// Python's `str.strip()`: Unicode whitespace and U+001C..U+001F.
fn py_strip(s: &str) -> &str {
    s.trim_matches(|c: char| c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c))
}

/// Python's `str.casefold()` as far as it can meet an ASCII name: lower
/// case, plus the full foldings that end in ASCII letters (sharp s, long s
/// and the Latin ligatures).
fn py_casefold(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for c in s.chars() {
        match c {
            '\u{df}' | '\u{1e9e}' => out.push_str("ss"),
            '\u{17f}' => out.push('s'),
            '\u{fb00}' => out.push_str("ff"),
            '\u{fb01}' => out.push_str("fi"),
            '\u{fb02}' => out.push_str("fl"),
            '\u{fb03}' => out.push_str("ffi"),
            '\u{fb04}' => out.push_str("ffl"),
            '\u{fb05}' | '\u{fb06}' => out.push_str("st"),
            c => out.extend(c.to_lowercase()),
        }
    }
    out
}

/// sensing.activity_kind: the Listen table row for a creature's last turn,
/// or None when it made no sound.
fn activity_kind(record: Option<&Value>) -> Option<&'static str> {
    let record = record?;
    let flag = |k: &str| record.get(k).is_some_and(truthy);
    if flag("silent") {
        return None;
    }
    if flag("combat") || flag("speaking") {
        return Some("combat");
    }
    if flag("running") {
        return Some("run");
    }
    let feet = record.get("feet").and_then(Value::as_f64).unwrap_or(0.0);
    let speed = record.get("speed").and_then(Value::as_f64).unwrap_or(0.0);
    if feet == 0.0 {
        return None;
    }
    Some(if speed != 0.0 && feet <= speed / 2.0 + 1e-9 { "half" } else { "full" })
}

/// One abilities.Turn.afflict record.
fn dot_record(r: &Value) -> bool {
    let Some(r) = r.as_object() else {
        return false;
    };
    let ends_ok = r.get("ends").map_or(true, ending_save);
    r.len() == 5 + usize::from(r.contains_key("ends")) + usize::from(r.contains_key("burning"))
        && r.get("burning").is_none_or(|b| b == &json!(true))
        && r.get("source").is_some_and(Value::is_u64)
        && r.get("group").and_then(Value::as_str).is_some_and(|g| !g.is_empty())
        && r.get("value").is_some_and(|v| is_int(v) || v.is_string())
        && r.get("kind").and_then(Value::as_str).is_some_and(|k| !k.is_empty())
        && r.get("left").is_some_and(|l| l.is_null() || l.as_i64().is_some_and(|n| n > 0))
        && ends_ok
}

/// abilities RETEST: a pending retest record {dos, groups, kind?, modifier,
/// source, stat} (abilities.Turn.d100_test).
fn retest_record(r: &Value) -> bool {
    let Some(r) = r.as_object() else {
        return false;
    };
    r.len() == 5 + usize::from(r.contains_key("kind"))
        && r.get("source").is_some_and(Value::is_u64)
        && r.get("dos").is_some_and(|d| d == "tens" || d == "plus_one")
        && r.get("groups").and_then(Value::as_array).is_some_and(|g| {
            !g.is_empty() && g.iter().all(|x| x.as_str().is_some_and(|x| !x.is_empty()))
        })
        && r.get("kind").map_or(true, test_kind)
        && r.get("modifier").is_some_and(|m| is_int(m) && m.as_i64().is_some_and(|m| (-200..=200).contains(&m)))
        && r.get("stat").and_then(Value::as_str).is_some_and(|k| CHARACTERISTICS.contains(&k))
}

/// abilities.validate_test: a RETEST's fail list, plain grouped encounter
/// modifiers on the tester with distinct groups.
fn retest_ok(e: &Value) -> bool {
    let tester = e.get("target").and_then(Value::as_str).unwrap_or("self");
    let Some(fail) = e.get("fail").and_then(Value::as_array) else {
        return false;
    };
    let mut groups: Vec<&str> = Vec::new();
    for m in fail {
        let Some(o) = m.as_object() else {
            return false;
        };
        let ok = o.get("op") == Some(&json!("mod"))
            && o.get("until") == Some(&json!("encounter"))
            && o.get("target").and_then(Value::as_str).unwrap_or("self") == tester
            && o.keys().all(|k| matches!(k.as_str(), "op" | "target" | "stat" | "value" | "until" | "group"));
        let Some(g) = o.get("group").and_then(Value::as_str).filter(|g| !g.is_empty()) else {
            return false;
        };
        if !ok || groups.contains(&g) {
            return false;
        }
        groups.push(g);
    }
    e.get("retest") == Some(&json!(true))
        && !fail.is_empty()
        && ["opposed", "fail_degrees", "fail_on"].iter().all(|k| e.get(*k).is_none())
}

/// A damage-over-time ending save: {"save": fort|ref|will, "dc": int}.
fn ending_save(v: &Value) -> bool {
    v.as_object().is_some_and(|o| {
        o.len() == 2
            && o.get("save").and_then(Value::as_str).is_some_and(|k| matches!(k, "fort" | "ref" | "will"))
            && o.get("dc").is_some_and(is_int)
    })
}

/// abilities.ESCAPES: the checks that end an entanglement.
const ESCAPES: [&str; 3] = ["str", "escape_artist", "grapple"];

/// abilities.validate_escape: escape checks and their DCs (1 or more).
fn escape_checks(v: &Value) -> bool {
    v.as_object().is_some_and(|o| {
        !o.is_empty() && o.iter().all(|(k, dc)| ESCAPES.contains(&k.as_str()) && is_int(dc) && dc.as_i64().is_some_and(|n| n >= 1))
    })
}

/// abilities.validate_entangle; a pulse is checked as a nested effect.
fn entangle_shape(e: &Map<String, Value>) -> bool {
    const KEYS: [&str; 20] = [
        "op", "target", "rounds", "escape", "anchored", "grapple", "pulse", "partial", "group", "reflect_tag",
        "condition", "contexts", "save", "dc", "half", "sr", "cl", "only", "except", "by_type",
    ];
    let flag = |v: Option<&Value>| v.map_or(true, Value::is_boolean);
    let ok = e.keys().all(|k| KEYS.contains(&k.as_str()))
        && e.get("target") == Some(&json!("other"))
        && !e.get("half").is_some_and(truthy)
        && e.get("rounds").map_or(true, |n| is_int(n) && n.as_i64().is_some_and(|n| n >= 1))
        && e.get("group").map_or(true, |g| g.as_str().is_some_and(|g| !g.is_empty()));
    if !ok {
        return false;
    }
    if e.contains_key("grapple") {
        return e.get("grapple").is_some_and(is_int)
            && !["escape", "anchored", "partial"].iter().any(|k| e.contains_key(*k))
            && e.get("pulse").map_or(true, Value::is_object);
    }
    !e.contains_key("pulse")
        && flag(e.get("anchored"))
        && e.get("escape").map_or(true, escape_checks)
        && e.get("partial").map_or(true, |p| {
            e.contains_key("save")
                && p.as_object().is_some_and(|p| {
                    !p.is_empty()
                        && p.keys().all(|k| k == "anchored" || k == "escape")
                        && flag(p.get("anchored"))
                        && p.get("escape").map_or(true, escape_checks)
                })
        })
}

/// One abilities.Turn.entangle record: its source, group, rounds left (null
/// without, or bound to the area that laid it), and either the condition
/// (anchored, escape checks) or the effect's grapple bonus and pulse.
fn entangled_record(r: &Value) -> bool {
    let Some(o) = r.as_object() else {
        return false;
    };
    let base = o.get("source").is_some_and(Value::is_u64)
        && o.get("group").and_then(Value::as_str).is_some_and(|g| !g.is_empty())
        && o.get("left").is_some_and(|l| l.is_null() || (is_int(l) && l.as_i64().is_some_and(|n| n >= 1)))
        && o.get("zone").map_or(true, Value::is_u64);
    if !base {
        return false;
    }
    if o.contains_key("grapple") {
        o.keys().all(|k| matches!(k.as_str(), "grapple" | "group" | "left" | "pulse" | "source" | "zone"))
            && o.get("grapple").is_some_and(is_int)
            && o.get("pulse").map_or(true, Value::is_object)
    } else {
        o.keys().all(|k| matches!(k.as_str(), "anchored" | "escape" | "group" | "left" | "source" | "zone"))
            && o.get("anchored").is_some_and(Value::is_boolean)
            && o.get("escape").map_or(true, escape_checks)
    }
}

/// abilities.immobile: held in a grapple, or anchored or grappled by an effect.
fn immobile(u: &Value) -> bool {
    u.get("snare").is_some() || u.get("held_by").is_some()
        || u.get("entangled").is_some_and(|r| r.get("anchored") == Some(&json!(true)) || r.get("grapple").is_some())
}

/// abilities.grappled: held by a creature or grappled by an effect.
fn grappled(u: &Value) -> bool {
    u.get("held_by").is_some() || u.get("entangled").is_some_and(|r| r.get("grapple").is_some())
}

/// Python truthiness of a JSON value (None, False, 0, "", [] and {} are false).
fn valid_boon_damage(boon: &Map<String, Value>) -> bool {
    let kind = boon.get("kind").and_then(Value::as_str);
    matches!(kind, Some("fire" | "cold" | "electricity" | "force" | "negative" | "psychic" | "sonic"))
        && boon.get("value").and_then(Value::as_str).and_then(parse_dice)
            .is_some_and(|(n, sides, bonus)| (1..=5).contains(&n) && matches!(sides, 6 | 8) && bonus == 0)
        && boon.get("level").and_then(Value::as_i64).is_some_and(|n| (1..=9).contains(&n))
        && boon.get("concentration").is_some_and(|value| {
            value.as_i64().is_some_and(|n| (-100000..=100000).contains(&n))
                || value.is_null() && matches!(kind, Some("fire" | "cold" | "electricity"))
        })
        && boon.get("mind_affecting").map_or(true, |value| kind == Some("psychic") && *value == json!(true))
        && boon.get("hit_effect").map_or(true, |value| {
            matches!((value.as_str(), boon.get("kind").and_then(Value::as_str)),
                     (Some("push_5"), Some("sonic")) | (Some("max_hp_loss"), Some("negative")))
        })
}

fn truthy(v: &Value) -> bool {
    match v {
        Value::Null => false,
        Value::Bool(b) => *b,
        Value::Number(n) => n.as_f64().is_some_and(|x| x != 0.0),
        Value::String(s) => !s.is_empty(),
        Value::Array(a) => !a.is_empty(),
        Value::Object(o) => !o.is_empty(),
    }
}

fn is_int(v: &Value) -> bool {
    v.is_i64() || v.is_u64()
}

// noncombat.py: the non-combat record vocabulary. A card's `noncombat`
// records compile no rule; the kernel checks their shape as
// noncombat.validate_noncombat does and echoes the card unchanged.
const NONCOMBAT_RECORD_KEYS: &[&str] = &[
    "name", "family", "edition", "book", "page", "category", "verdict", "fields", "timing",
    "effects", "text",
];
const NONCOMBAT_CATEGORIES: &[&str] = &[
    "utility", "divination", "information", "social", "knowledge", "technical", "test_modifier",
    "sensory", "movement", "proficiency", "background", "descriptive", "item", "table_resolved",
];
const NONCOMBAT_TIMING: &[&str] = &[
    "casting_time", "range", "area", "target", "effect", "duration", "saving_throw",
    "spell_resistance",
];
const NONCOMBAT_SENSES: &[&str] = &[
    "darkvision", "low-light vision", "see invisibility", "true seeing", "see in darkness",
    "infravision", "ultravision", "night vision", "dark sight", "telescopic vision",
    "microscopic vision", "detect magic", "lifesense", "deathwatch", "x-ray vision",
    "hyperspectral vision", "peripheral vision", "360 vision", "discriminatory smell",
    "acute hearing", "acute vision", "acute taste and smell", "acute touch", "parabolic hearing",
    "ultrahearing", "subsonic hearing", "sonar", "radar", "psychic sight", "witch sight",
    "unnatural senses", "danger sense", "empathy", "mindsight", "detect",
];
const NONCOMBAT_MODES: &[&str] = &[
    "fly", "swim", "climb", "burrow", "walk", "glide", "jump", "teleport", "plane shift",
    "water walking", "spider climb", "levitate",
];
const NONCOMBAT_PERIODS: &[&str] = &[
    "day", "week", "month", "year", "hour", "minute", "round", "session", "encounter", "use",
];
const NONCOMBAT_REVEALS: &[&str] = &[
    "alignment", "aura", "magic", "location", "direction", "distance", "presence", "number",
    "strength", "school", "thoughts", "emotions", "intent", "lies", "truth", "answers",
    "questions", "names", "identity", "history", "past", "future", "omens", "properties",
    "creature type", "map", "path", "languages", "meaning", "secrets", "dreams", "events",
    "condition", "contents", "traps", "doors", "weather", "time", "illusions", "invisible",
    "life", "death", "mana", "enchantment", "spells", "owner", "origin", "value",
];

/// Python's str.strip() emptiness (it also strips U+001C..U+001F).
fn py_blank(x: &str) -> bool {
    x.trim_matches(|c: char| c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c)).is_empty()
}

/// noncombat._text: a non-blank string of at most `limit` characters.
fn nc_text(v: &Value, limit: usize) -> bool {
    v.as_str().is_some_and(|x| !py_blank(x) && x.chars().count() <= limit)
}

fn nc_int(v: &Value, low: i64, high: i64) -> bool {
    is_int(v) && v.as_i64().is_some_and(|x| low <= x && x <= high)
}

fn nc_keys(m: &Map<String, Value>, want: &[&str]) -> bool {
    m.len() == want.len() && want.iter().all(|k| m.contains_key(*k))
}

/// noncombat.validate_effect.
fn valid_noncombat_effect(e: &Value) -> bool {
    let m = match e.as_object() {
        Some(m) => m,
        None => return false,
    };
    let op = m.get("op").and_then(Value::as_str).unwrap_or("");
    let keys: &[&str] = match op {
        "check_mod" => &["op", "check", "skill", "value"],
        "reaction_mod" => &["op", "value"],
        "sense" => &["op", "sense", "range_ft"],
        "movement" => &["op", "mode", "speed_ft"],
        "uses" => &["op", "count", "per"],
        "charges" => &["op", "count"],
        "information" => &["op", "reveals"],
        "proficiency" => &["op", "grant"],
        _ => return false,
    };
    if !nc_keys(m, keys) {
        return false;
    }
    let s = |k: &str| m[k].as_str().unwrap_or("");
    let null_or = |k: &str, low: i64, high: i64| m[k].is_null() || nc_int(&m[k], low, high);
    match op {
        "check_mod" => {
            nc_text(&m["check"], 160)
                && nc_int(&m["value"], -100, 100)
                && m["value"].as_i64() != Some(0)
                && (m["skill"].is_null() || nc_text(&m["skill"], 160))
        }
        "reaction_mod" => nc_int(&m["value"], -100, 100) && m["value"].as_i64() != Some(0),
        "sense" => m["sense"].is_string() && NONCOMBAT_SENSES.contains(&s("sense")) && null_or("range_ft", 1, 1000000),
        "movement" => m["mode"].is_string() && NONCOMBAT_MODES.contains(&s("mode")) && null_or("speed_ft", 1, 100000),
        "uses" => nc_int(&m["count"], 1, 1000) && m["per"].is_string() && NONCOMBAT_PERIODS.contains(&s("per")),
        "charges" => nc_int(&m["count"], 1, 1000),
        "information" => m["reveals"].as_array().is_some_and(|l| {
            !l.is_empty()
                && l.iter().all(|r| r.as_str().is_some_and(|r| NONCOMBAT_REVEALS.contains(&r)))
                && l.windows(2).all(|w| w[0].as_str() < w[1].as_str())
        }),
        _ => nc_text(&m["grant"], 160),
    }
}

/// noncombat.validate_record.
fn valid_noncombat_record(r: &Value) -> bool {
    let m = match r.as_object() {
        Some(m) if nc_keys(m, NONCOMBAT_RECORD_KEYS) => m,
        _ => return false,
    };
    let named = |k: &str| m[k].as_str().is_some_and(|x| !py_blank(x));
    let optional = |k: &str| m[k].is_null() || m[k].is_string();
    let fields = m["fields"].as_object().is_some_and(|f| {
        f.values().all(|v| v.is_null() || v.is_string() || v.is_boolean() || v.is_number())
    });
    let timing = m["timing"].as_object().is_some_and(|t| {
        t.iter().all(|(k, v)| NONCOMBAT_TIMING.contains(&k.as_str()) && nc_text(v, 160))
    });
    let verdict = m["verdict"].as_array().is_some_and(|l| {
        !l.is_empty() && l.iter().all(|v| nc_text(v, 400))
    });
    let effects = m["effects"].as_array().is_some_and(|l| {
        l.len() <= 64 && l.iter().all(valid_noncombat_effect)
    });
    let pointer = m["text"].as_object().is_some_and(|p| {
        nc_keys(p, &["export", "family", "book", "name", "sha256"])
            && p["export"].as_str() == Some("codex")
            && p["family"] == m["family"]
            && p["book"] == m["book"]
            && p["name"] == m["name"]
            && p["sha256"].as_str().is_some_and(|h| {
                h.len() == 64 && h.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
            })
    });
    named("name") && named("family") && named("edition") && optional("book") && optional("page")
        && m["category"].as_str().is_some_and(|c| NONCOMBAT_CATEGORIES.contains(&c))
        && verdict && fields && timing && effects && pointer
}

/// noncombat.validate_noncombat: label -> record.
fn valid_noncombat(v: &Value) -> bool {
    v.as_object().is_some_and(|m| {
        m.iter().all(|(label, r)| !py_blank(label) && valid_noncombat_record(r))
    })
}

/// sensing.validate_senses: published senses need a range (and only range,
/// source and hearing); any other sense a range, a source and what it
/// determines.
fn valid_senses(senses: &Value) -> bool {
    senses.as_object().is_some_and(|m| {
        m.iter().all(|(name, spec)| {
            let spec = match spec.as_object() {
                Some(x) => x,
                None => return false,
            };
            if !spec.get("range").and_then(Value::as_f64).is_some_and(|r| r >= 0.0) {
                return false;
            }
            if matches!(name.as_str(), "blindsight" | "blindsense" | "tremorsense" | "scent") {
                return spec.keys().all(|k| matches!(k.as_str(), "range" | "source" | "hearing"));
            }
            // str(spec.get("source", "")).strip(): only a missing or blank
            // string source is empty. Python's strip() also removes
            // U+001C..U+001F, which Rust's trim() keeps.
            let sourced = match spec.get("source") {
                None => false,
                Some(Value::String(x)) => {
                    !x.trim_matches(|c: char| c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c)).is_empty()
                }
                Some(_) => true,
            };
            sourced
                && matches!(spec.get("determines").and_then(Value::as_str), Some("presence" | "direction" | "location" | "sight"))
                && spec.keys().all(|k| matches!(k.as_str(), "range" | "source" | "determines" | "line_of_effect"))
        })
    })
}

/// `sheets.integer`: an exact int in range, else the reference message.
fn integer(v: &Value, low: i64, high: i64) -> R<i64> {
    match v.as_i64() {
        Some(x) if is_int(v) && low <= x && x <= high => Ok(x),
        _ => reject(format!("expected integer {low}..{high}, got {}", py_repr(v))),
    }
}

/// abilities.BREAK_FREE: every combatant's escape from an entanglement.
const BREAK_FREE: &str = "Break Free";

/// abilities.with_break_free over the turn's sheets: a unit entangled with a
/// way out, not held by a creature, whose sheet has neither a release rule
/// nor a rule of that name, gets the Break Free rule, last in its policy.
/// The shared sheets are copied only when one is added.
fn with_break_free(s: &Value, sheets: Rc<Value>) -> Rc<Value> {
    let Some(units) = s.get("units").and_then(Value::as_array) else {
        return sheets;
    };
    let need: Vec<usize> = units
        .iter()
        .enumerate()
        .filter(|(k, u)| {
            let Some(r) = u.get("entangled") else {
                return false;
            };
            let Some(rules) = sheets.get(*k).and_then(|x| x.get("rules")).and_then(Value::as_object) else {
                return false;
            };
            u.get("held_by").is_none()
                && (r.get("grapple").is_some() || r.get("escape").is_some_and(truthy))
                && !rules.contains_key(BREAK_FREE)
                && !rules.values().any(|x| {
                    x["effects"].as_array().is_some_and(|e| e.iter().any(|e| e["op"] == json!("release")))
                })
        })
        .map(|(k, _)| k)
        .collect();
    if need.is_empty() {
        return sheets;
    }
    let mut v = (*sheets).clone();
    for k in need {
        let Some(sheet) = v.get_mut(k).and_then(Value::as_object_mut) else {
            continue;
        };
        if let Some(rules) = sheet.get_mut("rules").and_then(Value::as_object_mut) {
            rules.insert(
                BREAK_FREE.into(),
                json!({"time": "main", "held": true, "cost": {}, "effects": [{"op": "release"}]}),
            );
        }
        if let Some(p) = sheet.get_mut("card").and_then(|c| c.get_mut("policy")).and_then(Value::as_array_mut) {
            p.push(json!(BREAK_FREE));
        }
    }
    Rc::new(v)
}

/// roster.Turn.held for a summons record in the state at `round`: the
/// last `concentration` rounds before `until` are the linger, not held.
fn held_record(r: &Value, round: i64) -> bool {
    let Some(linger) = r.get("concentration").and_then(Value::as_i64) else {
        return false;
    };
    r["state"] == json!("active")
        && r["from"].as_i64().is_some_and(|f| f <= round)
        && r["until"].as_i64().is_some_and(|u| round < u - linger)
}

/// `NdM[+K]` as `fused_round.roll_dice_expr` reads it.
fn parse_dice(expr: &str) -> Option<(i64, i64, i64)> {
    let s = expr.trim();
    let d = s.find(['d', 'D'])?;
    let count: i64 = s[..d].parse().ok().filter(|_| s[..d].bytes().all(|b| b.is_ascii_digit()))?;
    let rest = &s[d + 1..];
    let digits = rest.bytes().take_while(u8::is_ascii_digit).count();
    if digits == 0 {
        return None;
    }
    let sides: i64 = rest[..digits].parse().ok()?;
    let tail = rest[digits..].trim();
    let modifier = if tail.is_empty() {
        0
    } else {
        let sign = match tail.as_bytes()[0] {
            b'+' => 1,
            b'-' => -1,
            _ => return None,
        };
        let n = tail[1..].trim();
        if n.is_empty() || !n.bytes().all(|b| b.is_ascii_digit()) {
            return None;
        }
        sign * n.parse::<i64>().ok()?
    };
    Some((count, sides, modifier))
}

// ---------------------------------------------------------------- geometry

type P = [f64; 3];

/// A JSON number as Python reads it in arithmetic (bools count as 0 and 1).
fn real(v: &Value) -> Option<f64> {
    match v {
        Value::Bool(b) => Some(f64::from(u8::from(*b))),
        _ => v.as_f64(),
    }
}

fn coords(v: &Value) -> Option<P> {
    match v.as_array().map(Vec::as_slice) {
        Some([x, y, z]) => Some([real(x)?, real(y)?, real(z)?]),
        _ => None,
    }
}

/// roster.point: exactly three finite numbers, booleans refused.
fn point(v: &Value) -> Option<P> {
    match v.as_array().map(Vec::as_slice) {
        Some([x, y, z]) => Some([x.as_f64()?, y.as_f64()?, z.as_f64()?]),
        _ => None,
    }
}

/// Python's `math.dist`: the square root of the exact sum of squares,
/// correctly rounded. The sum is kept as a double-double and the root gets
/// one Newton correction, so integer and half-integer layouts match exactly.
fn dist(a: P, b: P) -> f64 {
    let (mut hi, mut lo) = (0.0f64, 0.0f64);
    for c in 0..3 {
        let d = a[c] - b[c];
        let p = d * d;
        let e = d.mul_add(d, -p);
        let s = hi + p;
        let v = s - hi;
        lo += (hi - (s - v)) + (p - v) + e;
        hi = s;
    }
    let s = hi + lo;
    let l = lo - (s - hi);
    if s <= 0.0 {
        return 0.0;
    }
    let r = s.sqrt();
    r + ((-r).mul_add(r, s) + l) / (2.0 * r)
}

/// roster.range_entry: earliest fraction of a→b within `radius` of `centre`.
/// Which coordinates of a point are JSON integers (Python ints).
fn kinds(v: &Value) -> [bool; 3] {
    let k = |c: usize| v.get(c).is_some_and(is_int);
    [k(0), k(1), k(2)]
}

/// Python 3.12+'s builtin `sum` over ints (`true`) and floats: the int
/// prefix exactly, the first float added plainly, then Neumaier compensation
/// for each further float while ints are added plainly.
fn pysum(items: &[(f64, bool)]) -> f64 {
    let mut k = 0;
    let mut whole = 0.0f64;
    while k < items.len() && items[k].1 {
        whole += items[k].0;
        k += 1;
    }
    if k == items.len() {
        return whole;
    }
    let (mut f, mut c) = (whole + items[k].0, 0.0f64);
    for &(x, int) in &items[k + 1..] {
        if int {
            f += x;
            continue;
        }
        let t = f + x;
        c += if f.abs() >= x.abs() { (f - t) + x } else { (x - t) + f };
        f = t;
    }
    if c != 0.0 && c.is_finite() {
        f += c;
    }
    f
}

/// terrain.within_cone: a 90-degree cone from `origin` toward `aim`.
/// `math.hypot` and `math.dist` share CPython's vector norm, so `dist` gives
/// both lengths; the projection adds as Python's `sum` does, with a product
/// an int only when all its coordinates are.
fn within_cone(origin: P, aim: P, point: P, ko: [bool; 3], ka: [bool; 3], kp: [bool; 3], length: f64) -> bool {
    let axis_length = dist(aim, origin);
    let distance = dist(point, origin);
    let items: Vec<(f64, bool)> = (0..3)
        .map(|c| ((aim[c] - origin[c]) * (point[c] - origin[c]), ko[c] && ka[c] && kp[c]))
        .collect();
    let projection = pysum(&items);
    axis_length > 0.0 && distance <= length && projection >= axis_length * distance / std::f64::consts::SQRT_2
}

/// terrain.within_line (LINE_AREA): a line `width` feet wide from `origin`
/// toward `aim`, `length` feet long; the lengths and projection as in
/// within_cone.
#[allow(clippy::too_many_arguments)]
fn within_line(origin: P, aim: P, point: P, ko: [bool; 3], ka: [bool; 3], kp: [bool; 3], length: f64, width: f64) -> bool {
    let axis_length = dist(aim, origin);
    let distance = dist(point, origin);
    let items: Vec<(f64, bool)> = (0..3)
        .map(|c| ((aim[c] - origin[c]) * (point[c] - origin[c]), ko[c] && ka[c] && kp[c]))
        .collect();
    let projection = pysum(&items);
    if !(axis_length > 0.0) || projection < 0.0 {
        return false;
    }
    let along = projection / axis_length;
    let across = distance * distance - along * along;
    let half = width / 2.0;
    along <= length && across <= half * half
}

/// terrain.LINE_WIDTH.
const LINE_WIDTH: f64 = 5.0;

/// roster.range_entry; `ka`, `kb`, `kc` mark the integer coordinates of
/// `a`, `b` and `centre`, which decide how Python's `sum` adds.
fn range_entry(a: P, b: P, centre: P, radius: Option<f64>, ka: [bool; 3], kb: [bool; 3], kc: [bool; 3]) -> Option<f64> {
    let Some(radius) = radius else {
        return Some(0.0);
    };
    let d = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
    let f = [a[0] - centre[0], a[1] - centre[1], a[2] - centre[2]];
    let dk = [ka[0] && kb[0], ka[1] && kb[1], ka[2] && kb[2]];
    let fk = [ka[0] && kc[0], ka[1] && kc[1], ka[2] && kc[2]];
    let aa = pysum(&[0, 1, 2].map(|c| (d[c] * d[c], dk[c])));
    let bb = 2.0 * pysum(&[0, 1, 2].map(|c| (f[c] * d[c], fk[c] && dk[c])));
    let cc = pysum(&[0, 1, 2].map(|c| (f[c] * f[c], fk[c]))) - radius * radius;
    if cc <= 1e-9 {
        return Some(0.0);
    }
    if aa == 0.0 {
        return None;
    }
    let disc = bb * bb - 4.0 * aa * cc;
    if disc < 0.0 {
        return None;
    }
    let t = (-bb - disc.sqrt()) / (2.0 * aa);
    (0.0..=1.0).contains(&t).then_some(t)
}

/// terrain.interval for a reach sphere (its bounding box plus the radius).
fn sphere_interval(a: P, b: P, centre: P, radius: f64, ka: [bool; 3], kb: [bool; 3]) -> Option<(f64, f64)> {
    let low = [centre[0] - radius, centre[1] - radius, centre[2] - radius];
    let high = [centre[0] + radius, centre[1] + radius, centre[2] + radius];
    interval(a, b, low, high, Some(radius), ka, kb)
}

/// terrain.interval: the fraction span of a→b inside a box (and its sphere
/// when `radius` is given), or None.
fn interval(a: P, b: P, low: P, high: P, radius: Option<f64>, ka: [bool; 3], kb: [bool; 3]) -> Option<(f64, f64)> {
    let (mut lo, mut hi) = (0.0f64, 1.0f64);
    for c in 0..3 {
        let (x, y, l, h) = (a[c], b[c], low[c], high[c]);
        if x == y {
            if !(l <= x && x <= h) {
                return None;
            }
        } else {
            let (p, q) = ((l - x) / (y - x), (h - x) / (y - x));
            let (u, v) = if q < p { (q, p) } else { (p, q) };
            lo = lo.max(u);
            hi = hi.min(v);
            if lo > hi {
                return None;
            }
        }
    }
    let Some(radius) = radius else {
        return Some((lo, hi));
    };
    let mid = |c: usize| (low[c] + high[c]) / 2.0;
    let delta = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
    let offset = [a[0] - mid(0), a[1] - mid(1), a[2] - mid(2)];
    // terrain.interval: the midpoint is a float, so only aa can sum ints.
    let aa = pysum(&[0, 1, 2].map(|c| (delta[c] * delta[c], ka[c] && kb[c])));
    let bb = pysum(&[0, 1, 2].map(|c| (delta[c] * offset[c], false)));
    let cc = pysum(&[0, 1, 2].map(|c| (offset[c] * offset[c], false))) - radius * radius;
    if aa == 0.0 {
        return (cc <= 0.0).then_some((lo, hi));
    }
    let disc = bb * bb - aa * cc;
    if disc < 0.0 {
        return None;
    }
    lo = lo.max((-bb - disc.sqrt()) / aa);
    hi = hi.min((-bb + disc.sqrt()) / aa);
    (lo <= hi).then_some((lo, hi))
}

/// terrain.crossed_reach_exit: the fraction where a segment that starts and
/// ends outside a reach sphere leaves it.
fn crossed_reach_exit(start: P, end: P, centre: P, reach: f64, ks: [bool; 3], ke: [bool; 3]) -> Option<f64> {
    if reach <= 0.0 || dist(start, centre).min(dist(end, centre)) <= reach {
        return None;
    }
    let (lo, hi) = sphere_interval(start, end, centre, reach, ks, ke)?;
    (hi - lo > 1e-10).then_some(hi)
}

/// terrain.point: three finite numbers, none of them a bool.
fn finite_point(v: &Value) -> Option<P> {
    let p = v.as_array()?;
    if p.len() != 3 || !p.iter().all(Value::is_number) {
        return None;
    }
    coords(v).filter(|p| p.iter().all(|c| c.is_finite()))
}

/// terrain.validate for one zone record. Python leaves start and end
/// untyped; the kernel accepts whole numbers only.
fn valid_zone(z: &Value) -> bool {
    let Some(m) = z.as_object() else { return false };
    if !m.keys().all(|k| {
        matches!(
            k.as_str(),
            "min" | "max" | "tags" | "start" | "end" | "radius" | "owner" | "effects" | "pulse" | "enter" | "drift" | "away" | "seek"
        )
    }) {
        return false;
    }
    // A persistent area (roster.Turn.area): its caster's index and the
    // damage or modifiers it applies to each creature in it, on a sphere
    // with a lifetime.
    if ["owner", "effects", "pulse", "enter", "drift", "away", "seek"].iter().any(|k| m.contains_key(*k)) {
        let effects_ok = m.get("effects").and_then(Value::as_array).is_some_and(|l| {
            !l.is_empty()
                && l.iter().all(|e| {
                    e.get("target") == Some(&json!("other")) && matches!(e.get("op").and_then(Value::as_str), Some("energy" | "mod" | "entangle"))
                })
        });
        if !(m.get("owner").is_some_and(|o| is_int(o) && o.as_u64().is_some())
            && effects_ok
            && m.contains_key("radius")
            && m.contains_key("start")
            && m.contains_key("end")
            && m.get("pulse").map_or(true, |p| p == "occupant")
            && m.get("enter").map_or(true, |p| p == "each" || p == "turn")
            // A drifting area carries where its caster stood when it was
            // cast; drift and seek are whole feet.
            && m.contains_key("drift") == m.contains_key("away")
            && !(m.contains_key("drift") && m.contains_key("seek"))
            && ["drift", "seek"].iter().all(|k| m.get(*k).map_or(true, |v| is_int(v) && v.as_i64().is_some_and(|n| n >= 1)))
            && m.get("away").map_or(true, |p| finite_point(p).is_some()))
        {
            return false;
        }
    }
    let (Some(low), Some(high)) = (m.get("min").and_then(finite_point), m.get("max").and_then(finite_point)) else {
        return false;
    };
    if !(0..3).all(|c| low[c] <= high[c]) {
        return false;
    }
    if !m.get("tags").and_then(Value::as_array).is_some_and(|t| t.iter().all(Value::is_string)) {
        return false;
    }
    if let Some(r) = m.get("radius") {
        let Some(r) = r.as_f64().filter(|_| r.is_number()) else { return false };
        // A moved area's corners are shifted floats (roster.Turn.move_area).
        if !(r > 0.0 && (0..3).all(|c| (high[c] - low[c] - 2.0 * r).abs() <= 1e-6)) {
            return false;
        }
    }
    let whole = |k: &str| m.get(k).map_or(Some(None), |v| v.as_i64().filter(|_| is_int(v)).map(Some));
    let (Some(start), Some(end)) = (whole("start"), whole("end")) else { return false };
    let start = start.unwrap_or(1);
    1 <= start && end.map_or(true, |e| start <= e)
}

/// terrain.interval of a→b (JSON points) against a validated zone.
fn zone_span(a: &Value, b: &Value, z: &Value) -> Option<(f64, f64)> {
    let (pa, pb) = (coords(a)?, coords(b)?);
    let (low, high) = (coords(&z["min"])?, coords(&z["max"])?);
    interval(pa, pb, low, high, z.get("radius").and_then(Value::as_f64), kinds(a), kinds(b))
}

fn zone_has(z: &Value, tags: &[&str]) -> bool {
    z["tags"].as_array().is_some_and(|t| t.iter().any(|t| t.as_str().is_some_and(|t| tags.contains(&t))))
}

fn lerp(a: P, b: P, t: f64) -> Value {
    json!([a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), a[2] + t * (b[2] - a[2])])
}

/// A parsed turn request (main.rs `dispatch` has already parsed the line).
pub fn resolve(mut v: Value) -> Result<Value, String> {
    if v.get("version") != Some(&json!(1))
        || !matches!(
            v.get("scope").and_then(Value::as_str),
            Some("simulation" | "replay")
        )
    {
        return Err("unsupported protocol or scope".into());
    }
    let turn = v
        .get_mut("turn")
        .and_then(Value::as_object_mut)
        .ok_or("turn request needs a state and a plan")?;
    if turn.keys().any(|k| {
        !matches!(k.as_str(), "state" | "plan" | "checkpoints" | "echo_static" | "keep_sheets" | "kept_sheets" | "key_order")
    }) {
        return Err("unknown turn request field".into());
    }
    // Checkpoints are recorded unless the caller declines them (nothing is
    // capturing the trace); every other part of the reply is the same.
    let capture = match turn.remove("checkpoints") {
        None => true,
        Some(Value::Bool(b)) => b,
        Some(_) => return Err("checkpoints must be true or false".into()),
    };
    // The turn never changes the sheets, the tape or the bundles; a caller
    // that keeps its own copy can leave them out of the reply.
    let echo = match turn.remove("echo_static") {
        None => true,
        Some(Value::Bool(b)) => b,
        Some(_) => return Err("echo_static must be true or false".into()),
    };
    let mut state = turn.remove("state").ok_or("turn request needs a state")?;
    // A caller stepping one encounter many times can send its compiled
    // sheets once ("keep_sheets": token) and name them afterwards
    // ("kept_sheets": token) with the state's "sheets" left out.
    let token = |v: Option<Value>, name: &str| match v {
        None => Ok(None),
        Some(Value::String(t)) => Ok(Some(t)),
        Some(_) => Err(format!("{name} must be a string")),
    };
    let keep = token(turn.remove("keep_sheets"), "keep_sheets")?;
    let kept = token(turn.remove("kept_sheets"), "kept_sheets")?;
    let object = state.as_object_mut().ok_or("the state must be a mapping")?;
    let sheets = if let Some(kept) = kept {
        if keep.is_some() || object.contains_key("sheets") {
            return Err("kept_sheets replaces the state's sheets".into());
        }
        KEPT.with(|k| match &*k.borrow() {
            Some((t, sheets)) if *t == kept => Some(Rc::clone(sheets)),
            _ => None,
        })
        .ok_or("kept sheets not found")?
    } else {
        let sheets = Rc::new(object.remove("sheets").unwrap_or(Value::Null));
        if let Some(keep) = keep {
            KEPT.with(|k| *k.borrow_mut() = Some((keep, Rc::clone(&sheets))));
        }
        sheets
    };
    let plan = match turn.remove("plan") {
        None | Some(Value::Null) => Map::new(),
        Some(Value::Object(m)) => m,
        Some(_) => return Err("a declaration must be a mapping".into()),
    };
    // The kernel's mappings are sorted; the reference walks some of them in
    // insertion order. The caller names that order where it decides play.
    let order = turn.remove("key_order").unwrap_or(Value::Null);
    let mut reply = run(state, Rc::clone(&sheets), plan, capture, order);
    if let Some(state) = reply.get_mut("state").and_then(Value::as_object_mut) {
        if echo {
            // The turn is over, so only the cache can still share the sheets.
            state.insert("sheets".into(), Rc::try_unwrap(sheets).unwrap_or_else(|rc| (*rc).clone()));
        } else {
            for key in STATIC_KEYS {
                state.remove(*key);
            }
        }
    }
    Ok(reply)
}

/// abilities.modifier_stat: whether a mod op may name this stat.
pub(crate) fn modifier_stat(stat: &str) -> bool {
    mod_stat(stat).is_ok()
}

/// A distance of math.inf in an event (an opponent on another plane): this
/// text in the kernel's JSON tree, written as `Infinity` in the reply line,
/// which is what Python's json writes and reads for float("inf").
pub const INFINITE: &str = "\u{f8ff}Infinity";

/// The encounter checkpoint format this release reads and writes back
/// unchanged (state key "format"; a checkpoint without it is read as this).
pub const FORMAT: &str = "new-path-encounter/1";

/// A parsed run request: kernel turns with empty plans until the state has a
/// winner or `limit` turns have run, as roster.step looped by a caller.
/// Replies {"state", "logs"}; a turn the kernel refuses stops the run with
/// that turn's {"unsupported"} or {"rejected"} and the turn index.
pub fn run_to_winner(mut v: Value) -> Result<Value, String> {
    if v.get("version") != Some(&json!(1))
        || !matches!(v.get("scope").and_then(Value::as_str), Some("simulation" | "replay"))
    {
        return Err("unsupported protocol or scope".into());
    }
    let request = v
        .get_mut("run")
        .and_then(Value::as_object_mut)
        .ok_or("run request needs a state and a limit")?;
    if request.keys().any(|k| !matches!(k.as_str(), "state" | "limit" | "key_order")) {
        return Err("unknown run request field".into());
    }
    let limit = request
        .get("limit")
        .and_then(Value::as_u64)
        .ok_or("run limit must be a non-negative integer")?;
    // As for a turn request: the reference's mapping orders the sorted
    // kernel maps lose. A turn never adds or removes those records, so one
    // order serves every turn of the run.
    let order = request.remove("key_order").unwrap_or(Value::Null);
    let mut state = request.remove("state").ok_or("run request needs a state")?;
    let object = state.as_object_mut().ok_or("the state must be a mapping")?;
    let had_sheets = object.contains_key("sheets");
    let sheets = Rc::new(object.remove("sheets").unwrap_or(Value::Null));
    let mut logs = Vec::new();
    for n in 0..limit {
        if state.get("winner").is_some_and(|w| !w.is_null()) {
            break;
        }
        let mut reply = run(state, Rc::clone(&sheets), Map::new(), false, order.clone());
        if let Some(why) = reply.get("unsupported") {
            return Ok(json!({"unsupported": why, "turn": n}));
        }
        if let Some(why) = reply.get("rejected") {
            return Ok(json!({"rejected": why, "turn": n}));
        }
        let Some(m) = reply.as_object_mut() else {
            return Err("kernel turn gave no reply".into());
        };
        state = m.remove("state").ok_or("kernel turn gave no state")?;
        logs.push(m.remove("log").unwrap_or(Value::Null));
    }
    if let Some(object) = state.as_object_mut().filter(|_| had_sheets) {
        object.insert("sheets".into(), Rc::try_unwrap(sheets).unwrap_or_else(|rc| (*rc).clone()));
    }
    Ok(json!({"state": state, "logs": logs}))
}

thread_local! {
    /// The sheets last sent with "keep_sheets", by their token.
    static KEPT: std::cell::RefCell<Option<(String, Rc<Value>)>> = const { std::cell::RefCell::new(None) };
}

thread_local! {
    /// The last sheets that passed Turn::check_sheet.
    static CHECKED: std::cell::RefCell<std::rc::Weak<Value>> = const { std::cell::RefCell::new(std::rc::Weak::new()) };
}

/// State keys a turn reads but never writes.
pub const STATIC_KEYS: &[&str] = &["sheets", "tape", "bundles"];

pub fn run(state: Value, sheets: Rc<Value>, plan: Map<String, Value>, capture: bool, order: Value) -> Value {
    let mut t = match Turn::new(state, sheets, order) {
        Ok(t) => t,
        Err(Stop::Unsupported(why)) => return json!({ "unsupported": why }),
        Err(Stop::Rejected(why)) => return json!({"rejected": why, "checkpoints": []}),
    };
    t.capture = capture;
    t.checkpoint("begin", Value::Object(plan.clone()));
    match t.turn(plan) {
        Ok(log) => {
            t.checkpoint("end", log.clone());
            t.settle();
            // Move the state and checkpoints into the reply: json! would
            // serialize them by reference, re-encoding all of them.
            let mut reply = Map::new();
            reply.insert("state".into(), std::mem::take(&mut t.s));
            reply.insert("log".into(), log);
            reply.insert("checkpoints".into(), Value::Array(std::mem::take(&mut t.checkpoints)));
            reply.insert("transitions".into(), Value::Object(std::mem::take(&mut t.ops)));
            if let Some((actor, n, added)) = t.started.take() {
                reply.insert("started".into(), json!({"actor": actor, "checkpoint": n, "added": added}));
            }
            if !t.entangled_first.is_empty() {
                reply.insert("entangled_first".into(), json!(std::mem::take(&mut t.entangled_first)));
            }
            if !t.entangled_last.is_empty() {
                reply.insert("entangled_last".into(), json!(std::mem::take(&mut t.entangled_last)));
            }
            Value::Object(reply)
        }
        Err(Stop::Rejected(why)) => {
            t.checkpoint("exception", json!({"type": "ValueError", "message": why}));
            let mut reply = Map::new();
            reply.insert("rejected".into(), json!(why));
            reply.insert("checkpoints".into(), Value::Array(std::mem::take(&mut t.checkpoints)));
            reply.insert("transitions".into(), Value::Object(std::mem::take(&mut t.ops)));
            if let Some((actor, n, added)) = t.started.take() {
                reply.insert("started".into(), json!({"actor": actor, "checkpoint": n, "added": added}));
            }
            Value::Object(reply)
        }
        Err(Stop::Unsupported(why)) => json!({ "unsupported": why }),
    }
}

/// What fight.py's `approach` planner reads from `roster.Turn(state)` before
/// a turn is declared: the acting creature, whether it is present, and the
/// opposing creatures it can see (present ones only; every other creature
/// while it attacks wildly, 40K Shock Table 131-140), each with whether it
/// is disabled. Nothing is rolled and the state is not changed.
pub struct Outlook {
    pub actor: usize,
    pub present: bool,
    /// (roster index, disabled) of each present, visible opponent, in roster order.
    pub enemies: Vec<(usize, bool)>,
}

pub fn outlook(state: Value, sheets: Rc<Value>, order: Value) -> Result<Outlook, Stop> {
    let mut t = Turn::new(state, sheets, order)?;
    let i = t.i;
    if !t.present(i) {
        return Ok(Outlook { actor: i, present: false, enemies: Vec::new() });
    }
    // fight.approach: a creature attacking wildly (40K Shock Table 131-140,
    // abilities.Turn.shock_row) goes for the nearest creature of either side.
    let wild = t.mod_sum(i, "wild_attack") > 0;
    let mut enemies = Vec::new();
    for j in 0..t.n {
        if j != i && (wild || t.team(j) != t.team(i)) && t.present(j) && t.sees(i, j) {
            let disabled = t.disabled(j);
            enemies.push((j, disabled));
        }
    }
    Ok(Outlook { actor: i, present: true, enemies })
}

/// `roster.Turn(state)` as a planner reads it before declaring a turn: the
/// pit's scripted planner (pit.choose) asks who sees whom, which limbs are
/// crippled, the nonlethal condition, whether a disarm is open, and what the
/// terrain holds. Nothing is rolled and the caller's state is not changed.
pub struct Scout(Turn);

pub fn scout(state: Value, sheets: Rc<Value>, order: Value) -> Result<Scout, Stop> {
    Turn::new(state, sheets, order).map(Scout)
}

impl Scout {
    /// Turn.i: the roster index of the creature about to act.
    pub fn actor(&self) -> usize {
        self.0.i
    }
    /// Turn.s as the turn holds it once built (units, actors, dropped).
    pub fn state(&self) -> &Value {
        &self.0.s
    }
    /// Turn.rules[k]: the sheet's compiled rules.
    pub fn rules(&self, k: usize) -> &Value {
        &self.0.sheets[k]["rules"]
    }
    /// roster.Turn.sees.
    pub fn sees(&self, a: usize, b: usize) -> bool {
        self.0.sees(a, b)
    }
    /// abilities.Turn.adaptive.
    pub fn adaptive(&self, k: usize) -> bool {
        self.0.adaptive[k]
    }
    /// Defender.crippled: the crippled limbs.
    pub fn crippled(&self, k: usize) -> Vec<String> {
        self.0.nat(k, "crippled").as_array().into_iter().flatten().filter_map(Value::as_str).map(String::from).collect()
    }
    /// Defender.nonlethal_condition.
    pub fn nonlethal_condition(&mut self, k: usize) -> Option<String> {
        self.0.condition(k)
    }
    /// roster.Turn.disarm_available.
    pub fn disarm_available(&mut self, attacker: usize, defender: usize) -> bool {
        self.0.disarm_available(attacker, defender)
    }
    /// terrain.tags(Turn.zones, p).
    pub fn tags(&self, p: &Value) -> Vec<String> {
        self.0.tags(p)
    }
    /// terrain.clear(Turn.zones, a, b, blocked).
    pub fn clear(&self, a: &Value, b: &Value, blocked: &[&str]) -> bool {
        self.0.clear(a, b, blocked)
    }
}

/// What abilities.initiative adds to the card's fused initiative: an initial
/// Dexterity change (D35E entity.js:3051) and the unit's initial
/// "initiative" modifiers, consolidated by bonus type.
/// The error is the reference's ValueError (a Dexterity change without a
/// base score).
pub fn initiative_change(card: &Value, mods: &Value) -> Result<i64, String> {
    let named = mods.as_array().into_iter().flatten().filter(|m| m["stat"] == "initiative");
    match ability_delta(card, mods, "dex") {
        Ok(change) => Ok(change + mod_total(named)),
        Err(Stop::Rejected(message)) => Err(message),
        Err(_) => Err(MISSING_SCORE.to_string()),
    }
}

/// Python's `math.dist` of two points, as the turn computes it.
pub fn distance(a: [f64; 3], b: [f64; 3]) -> f64 {
    dist(a, b)
}

/// Python's `round(x, 3)`.
pub fn round3(x: f64) -> f64 {
    py_round3(x)
}

/// Python's `repr` of a JSON value, as the turn prints it.
pub fn python_repr(v: &Value) -> String {
    py_repr(v)
}

#[derive(Default)]
struct Tumbling {
    /// Actors in declared tie order (tumble_order).
    priority: Vec<usize>,
    /// Opponents already rolled against on this move (+2 DC each).
    checked: Vec<usize>,
    /// Accelerated Tumble: -10.
    penalty: i64,
    /// roster.tumble_surface at the current destination (or crossing point).
    surface: Vec<(String, i64)>,
}

/// A unit's current form record, read from the shared sheets ({} when the
/// unit has no form or the card lacks it).
#[derive(Clone)]
struct FormRef {
    sheets: Rc<Value>,
    k: usize,
    name: Option<String>,
}

static EMPTY_FORM: std::sync::LazyLock<Value> = std::sync::LazyLock::new(|| json!({}));

impl std::ops::Deref for FormRef {
    type Target = Value;
    fn deref(&self) -> &Value {
        self.name
            .as_deref()
            .and_then(|f| self.sheets[self.k]["card"].get("forms").and_then(|forms| forms.get(f)))
            .unwrap_or(&EMPTY_FORM)
    }
}

struct Turn {
    s: Value,
    /// The compiled sheets: read-only, shared with the kept-sheets cache.
    sheets: Rc<Value>,
    n: usize,
    /// The reference's tape-less dice; None when a retained tape is replayed.
    rng: Option<crate::pyrandom::Random>,
    i: usize,
    round: i64,
    ids: Vec<String>,
    target: Option<usize>,
    events: Vec<Value>,
    dice: Vec<Value>,
    checkpoints: Vec<Value>,
    /// The actor whose ongoing spells start_effects popped, the checkpoints
    /// recorded before it, and the unit keys it added; None when it never
    /// ran (the reply's "started").
    started: Option<(usize, usize, Vec<String>)>,
    /// Units entangled this turn before they had dreams: roster inserts the
    /// record before bind's keys there (the reply's "entangled_first").
    entangled_first: Vec<usize>,
    /// Units whose entanglement ended this turn: roster pops the record.
    entangle_removed: Vec<usize>,
    /// Units entangled again after such an end: roster's record then follows
    /// every key the unit held (the reply's "entangled_last").
    entangled_last: Vec<usize>,
    /// Record checkpoints (event_trace capture); off when nobody reads them.
    capture: bool,
    depth: u32,
    swift: bool,
    trace: bool,
    /// abilities.Turn.profile locals the swing reads: a Parry seen in this
    /// profile, and the offsets still to come after the current slot.
    saw_parry: bool,
    later_offsets: Vec<i64>,
    /// abilities.Turn.last_blow: a Deathblow strike is being resolved.
    last_blow: bool,
    ops: Map<String, Value>,
    /// A Ready declared this turn (roster.Turn.declaration).
    declaration: Option<Value>,
    /// The move action was spent moving (roster.Turn.moved).
    moved: bool,
    charge_attack: Option<String>,
    /// abilities.Turn.fire: the rule whose effects run (POWER_FIELD).
    firing: Option<String>,
    /// abilities.Turn.hit_location: focus_hit_soak's hit location, popped by
    /// the energy op's 40K CRITICAL DAMAGE.
    hit_location: Option<String>,
    /// The Tumble check under way for this move (roster `check`).
    tumbling: Tumbling,
    /// abilities.Turn.window: the open reaction window's facts.
    window: Map<String, Value>,
    /// abilities.Turn.lock: a recovery (lock_prepared) fired this turn.
    lock: bool,
    /// roster.Turn.paying_stride.
    paying_stride: bool,
    /// abilities.Turn.pending_recovery.
    pending_recovery: bool,
    /// abilities.Turn.pending_expertise: (main action, amount, receipt).
    pending_expertise: Option<(String, i64, Value)>,
    /// abilities.Turn.purge_selection: (actor, main action, condition group).
    purge_selection: Option<(usize, String, String)>,
    /// roster.Turn.flanking_pair: an adjudicated flank for this turn only.
    flanking_pair: Option<(usize, usize)>,
    /// abilities.Turn.adaptive: actors whose reactions tactics.select ranks.
    adaptive: Vec<bool>,
    /// tactics_revision 2 (tactics.select `cautious`), per actor.
    cautious: Vec<bool>,
    /// tactics_revision given per actor: a novice's trace says sheet order.
    tiers: bool,
    /// The caution step per actor: 0 neutral, -1 slightly lower.
    caution: Vec<i64>,
    /// roster.Turn.pair: who faces whom during a Cleave swing.
    pair: Option<(usize, usize)>,
    /// roster.Turn.enter_areas: the (area, creature) entries already made.
    entered_areas: Vec<(usize, usize)>,
    /// HP lost by a caster while a summoning is under way (roster Body.watch).
    watch: Vec<Option<Vec<i64>>>,
    /// What temporary hit points took of the packet being applied to a
    /// watched caster (roster Body "carry").
    carry: Vec<i64>,
    /// abilities.Turn.soaked (TEMP_HP): the points each unit's temporary hit
    /// points absorbed, for the measures of damage dealt that compare hit
    /// points (only differences across one strike are read).
    soaked: Vec<i64>,
    /// The `summons` keys in the reference's mapping order (key_order
    /// "summons"; roster.start's actor order when the caller names none).
    summon_keys: Vec<String>,
    /// Each sheet's summoning rules in the sheet's rule order (key_order
    /// "summon_rules"), when the caller names it.
    summon_rules: Option<Vec<Vec<String>>>,
    /// roster.Turn.senses per actor, in the reference's order.
    senses: Vec<Vec<(String, Value)>>,
    /// A sense on some sheet (roster.Turn.sensing_active).
    sensing: bool,
    /// roster.Turn.bind's `dream` alias: whose record in `dreams` each
    /// unit's current dream is (popped at the start and end of a turn).
    partner: Vec<Option<usize>>,
    /// roster.Turn.self_actions: with no visible opponent, main or swift
    /// names an action that then targets the actor itself.
    self_actions: bool,
    /// roster Body.track: whose hp and nonlethal each body reads and writes.
    hp_owner: Vec<usize>,
    /// roster Pools.shared: each shared pool key and the body that owns it.
    pool_owner: Vec<Map<String, Value>>,
}

impl Turn {
    fn new(mut s: Value, sheets: Rc<Value>, key_order: Value) -> R<Turn> {
        let sheets = with_break_free(&s, sheets);
        let sh: &Value = &sheets;
        let state = match s.as_object() {
            Some(m) => m,
            None => return unsupported("state must be a mapping"),
        };
        for k in state.keys() {
            if !STATE_KEYS.contains(&k.as_str()) {
                return unsupported(format!("state key {k}"));
            }
        }
        // A checkpoint stamped by another release's encounter format.
        if state.get("format").is_some_and(|f| f.as_str() != Some(FORMAT)) {
            return unsupported("unsupported checkpoint format");
        }
        if let Some(d) = state.get("stun_duration") {
            if !matches!(d.as_str(), Some("current" | "next_target_end")) {
                return unsupported("stun duration");
            }
        }
        // roster.start turns the reserve_save and delay_stun actor ids into
        // roster indices; decline_cleave keeps the ids.
        let actors = state.get("actors").and_then(Value::as_array).map_or(0, Vec::len) as u64;
        for key in ["reserve_save", "delay_stun"] {
            if !state.get(key).map_or(true, |l| l.as_array().is_some_and(|l| l.iter().all(|x| x.as_u64().is_some_and(|x| x < actors)))) {
                return unsupported(format!("{key} actors"));
            }
        }
        if !state.get("decline_cleave").map_or(true, |l| l.as_array().is_some_and(|l| l.iter().all(Value::is_string))) {
            return unsupported("decline_cleave actors");
        }
        // Scene geometry (terrain.validate), pinpoint memory and the actors
        // that keep their concealment.
        if !state.get("zones").map_or(true, |z| z.as_array().is_some_and(|z| z.iter().all(valid_zone))) {
            return unsupported("zone record");
        }
        let actor_count = state["actors"].as_array().map_or(0, Vec::len) as u64;
        if state.get("zones").and_then(Value::as_array).is_some_and(|z| {
            z.iter().any(|z| z.get("owner").and_then(Value::as_u64).is_some_and(|o| o >= actor_count))
        }) {
            return unsupported("zone record");
        }
        if !state.get("fixes").map_or(true, |f| {
            f.as_object().is_some_and(|f| f.values().all(|t| t.as_object().is_some_and(|t| t.values().all(|p| finite_point(p).is_some()))))
        }) {
            return unsupported("fixes");
        }
        // A string would substring-match in the reference.
        if !state.get("preserve_concealment").map_or(true, |l| l.as_array().is_some_and(|l| l.iter().all(Value::is_string))) {
            return unsupported("preserve_concealment actors");
        }
        // Without a retained tape the reference rolls
        // random.Random(f"{seed}/ability/{index}"), as abilities.Turn does.
        let rng = match state.get("tape") {
            Some(t) if t.is_array() => None,
            Some(_) => return unsupported("dice without a retained tape"),
            None => {
                let seed = match state.get("seed") {
                    Some(Value::String(x)) => x.clone(),
                    Some(x) if is_int(x) => x.to_string(),
                    _ => return unsupported("dice seed"),
                };
                let index = match state.get("index") {
                    Some(x) if is_int(x) => x.to_string(),
                    _ => return unsupported("dice index"),
                };
                Some(crate::pyrandom::Random::from_str(&format!("{seed}/ability/{index}")))
            }
        };
        // roster's dropped items: actor id -> form -> where it lies.
        let point = |p: &Value| p.as_array().is_some_and(|p| p.len() == 3 && p.iter().all(Value::is_number));
        if !state.get("dropped").map_or(true, |d| {
            d.as_object().is_some_and(|d| d.values().all(|f| f.as_object().is_some_and(|f| f.values().all(point))))
        }) {
            return unsupported("dropped items");
        }
        let units = state.get("units").and_then(Value::as_array).map_or(0, Vec::len);
        let actors = state.get("actors").and_then(Value::as_array).map_or(0, Vec::len);
        let sheet_count = sh.as_array().map_or(0, Vec::len);
        let order: Vec<usize> = state
            .get("order")
            .and_then(Value::as_array)
            .map(|o| o.iter().filter_map(|x| x.as_u64().map(|x| x as usize)).collect())
            .unwrap_or_default();
        let n = units;
        let mut sorted = order.clone();
        sorted.sort_unstable();
        // roster.start: at least two creatures, one sheet, unit and order
        // slot each. Nothing in the turn bounds the roster from above.
        if n < 2 || actors != n || sheet_count != n || sorted != (0..n).collect::<Vec<_>>() {
            return unsupported("roster shape");
        }
        let index = match state.get("index").and_then(Value::as_u64) {
            Some(x) => x,
            None => return unsupported("turn index"),
        };
        // roster: escaped actors are ids that left by their exit point.
        let escaped_ok = state.get("escaped").and_then(Value::as_array).is_some_and(|e| {
            let ids: Vec<&str> = state["actors"].as_array().into_iter().flatten().filter_map(|a| a["id"].as_str()).collect();
            e.iter().all(|x| x.as_str().is_some_and(|x| ids.contains(&x)))
                && e.iter().enumerate().all(|(n, x)| !e[..n].contains(x))
        });
        if !escaped_ok {
            return unsupported("escaped actors");
        }
        if !state
            .get("score")
            .and_then(Value::as_array)
            .is_some_and(|x| x.len() == n && x.iter().all(Value::is_i64))
        {
            return unsupported("score");
        }
        // roster: adaptive is True, False or a list of actor indices; the
        // tactical revision is 1 or 2.
        let adaptive: Vec<bool> = match state.get("adaptive") {
            None | Some(Value::Bool(false)) => vec![false; n],
            Some(Value::Bool(true)) => vec![true; n],
            Some(Value::Array(a)) if a.iter().all(|x| x.as_u64().is_some_and(|x| (x as usize) < n)) => {
                (0..n).map(|k| a.contains(&json!(k))).collect()
            }
            Some(_) => return unsupported("adaptive actors"),
        };
        // Owner rulings, 7 December 2026: the revision is global or one
        // entry per actor, and caution is one entry per actor.
        let tier = |v: &Value| if v == &json!(1) { Some(false) } else if v == &json!(2) { Some(true) } else { None };
        let tiers = matches!(state.get("tactics_revision"), Some(Value::Array(_)));
        let cautious: Vec<bool> = match state.get("tactics_revision") {
            None => vec![false; n],
            Some(Value::Array(l)) if l.len() == n && l.iter().all(|v| tier(v).is_some()) => {
                l.iter().map(|v| tier(v).unwrap_or(false)).collect()
            }
            Some(v) if tier(v).is_some() => vec![tier(v).unwrap_or(false); n],
            Some(_) => return unsupported("tactical revision"),
        };
        let caution: Vec<i64> = match state.get("caution") {
            None => vec![0; n],
            Some(Value::Array(l)) if l.len() == n && l.iter().all(|v| v == &json!(0) || v == &json!(-1)) => {
                l.iter().map(|v| v.as_i64().unwrap_or(0)).collect()
            }
            Some(_) => return unsupported("caution"),
        };
        let trace = match state.get("trace_choices") {
            None => false,
            Some(Value::Bool(b)) => *b,
            Some(_) => return unsupported("trace_choices flag"),
        };
        let mut ids = Vec::new();
        let mut teams = Vec::new();
        let names: Vec<&str> =
            state["actors"].as_array().into_iter().flatten().filter_map(|a| a.get("id").and_then(Value::as_str)).collect();
        for a in state["actors"].as_array().into_iter().flatten() {
            let a = match a.as_object() {
                Some(a) => a,
                None => return unsupported("actor record"),
            };
            // roster.start: known identities are actor ids; roster.Turn.aware
            // appends to the list.
            if !a.get("known").map_or(true, |k| {
                k.as_array().is_some_and(|l| l.iter().all(|x| x.as_str().is_some_and(|x| names.contains(&x))))
            }) {
                return unsupported("actor known identities");
            }
            if let Some(k) = a
                .keys()
                .find(|k| !ACTOR_KEYS.contains(&k.as_str()))
            {
                return unsupported(format!("actor key {k}"));
            }
            // roster.start: a plane is a non-blank name ("material" when absent).
            if !a.get("plane").map_or(true, |p| p.as_str().is_some_and(|p| !p.trim().is_empty())) {
                return unsupported("actor plane");
            }
            if !a.get("speed").map_or(true, |s| is_int(s) && s.as_i64().is_some_and(|s| s >= 0)) {
                return unsupported("actor speed");
            }
            if !a.get("reach").map_or(true, |s| is_int(s) && s.as_i64().is_some_and(|s| s >= 0)) {
                return unsupported("actor reach");
            }
            if !a.get("fly").map_or(true, |s| is_int(s) && s.as_i64().is_some_and(|s| s >= 0)) {
                return unsupported("actor fly speed");
            }
            if !a.get("arrival").map_or(true, |s| is_int(s) && s.as_i64().is_some_and(|s| s >= 1)) {
                return unsupported("actor arrival");
            }
            if !a.get("regeneration").map_or(true, |s| is_int(s) && s.as_i64().is_some_and(|s| s >= 0)) {
                return unsupported("actor regeneration");
            }
            if !a.get("regen_start").map_or(true, |s| is_int(s) && s.as_i64().is_some_and(|s| s >= 1)) {
                return unsupported("actor regen_start");
            }
            if !a.get("exit").map_or(true, |x| coords(x).is_some_and(|p| p.iter().all(|c| c.is_finite()))) {
                return unsupported("actor exit point");
            }
            if a.contains_key("summoned_by") && a.contains_key("arrival") {
                return unsupported("summoned creature with arrival");
            }
            if !a.get("tumble").map_or(true, is_int) {
                return unsupported("actor Tumble bonus");
            }
            // roster.start: positive half extents of the space an actor fills.
            if !a.get("occupied_half").map_or(true, |h| finite_point(h).is_some_and(|h| h.iter().all(|x| *x > 0.0))) {
                return unsupported("occupied half extents");
            }
            // roster's disarm profiles: per held form, the attack and the grip.
            let profile = |p: &Value| {
                p.as_object().is_some_and(|p| {
                    p.keys().all(|k| matches!(k.as_str(), "attack" | "grip" | "locked"))
                        && p.get("attack").is_some_and(Value::is_i64)
                        && p.get("grip").and_then(Value::as_str).is_some_and(|g| matches!(g, "light" | "one_hand" | "two_hand"))
                        && p.get("locked").map_or(true, Value::is_boolean)
                })
            };
            if !a.get("disarm_profiles").map_or(true, |d| d.as_object().is_some_and(|d| d.values().all(profile)))
                || !a.get("disarm_size").map_or(true, Value::is_i64)
                || !a.get("counter_disarm").map_or(true, Value::is_boolean)
            {
                return unsupported("disarm profile");
            }
            let strings = |v: &Value| v.as_array().is_some_and(|l| l.iter().all(|x| x.as_str().is_some_and(|x| !x.is_empty())));
            let table = |v: &Value, ok: &dyn Fn(&Value) -> bool| v.as_object().is_some_and(|m| m.values().all(ok));
            let feet = |v: &Value| v.as_f64().is_some_and(|x| x >= 0.0);
            // roster.start: a.integer(x, 0) for sight ranges and shadow step.
            let range = |v: &Value| is_int(v) && v.as_i64().is_some_and(|x| (0..=100000).contains(&x));
            // roster.start: the creatures an actor can perceive name actors;
            // sight is a range like darkvision. Any invisible flag is read for
            // its truth (roster.Turn.sees).
            if !a.get("perceived").map_or(true, |v| {
                v.as_array().is_some_and(|l| l.iter().all(|x| x.as_str().is_some_and(|x| names.contains(&x))))
            }) {
                return unsupported("actor perceived identities");
            }
            if !a.get("languages").map_or(true, strings)
                || !a.get("living").map_or(true, Value::is_boolean)
                || !a.get("sight").map_or(true, range)
                || !a.get("darkvision").map_or(true, range)
                || !a.get("true_sight").map_or(true, range)
                || !a.get("shadow_step").map_or(true, range)
                || !a.get("audible").map_or(true, Value::is_boolean)
                || !a.get("thermal_signature").map_or(true, Value::is_boolean)
                || !a.get("senses").map_or(true, valid_senses)
                || !a.get("dodge_target").map_or(true, Value::is_string)
                || !a.get("dodge_override").map_or(true, dodge_override)
                || !a.get("ranges").map_or(true, |v| table(v, &feet))
                || !a.get("requires_ground").map_or(true, |v| table(v, &|t: &Value| t.is_string()))
                || !a.get("omitted_lethal_triggers").map_or(true, |v| table(v, &|t: &Value| t.is_string()))
                || !a.get("lethal_bindings").map_or(true, |v| {
                    table(v, &|b: &Value| {
                        b.as_object().is_some_and(|b| {
                            b.len() == 5
                                && matches!(b.get("save").and_then(Value::as_str), Some("fort" | "ref" | "will"))
                                && b.get("dc").is_some_and(|d| d.as_i64().is_some_and(|d| d >= 0))
                                && matches!(b.get("success").and_then(Value::as_str), Some("half" | "negate"))
                                && b.get("odd_to").is_some_and(Value::is_string)
                                && b.get("targets").is_some_and(|t| {
                                    t == "burst" || t.as_array().is_some_and(|l| l.iter().all(Value::is_string))
                                })
                        })
                    })
                })
                || !a.get("fields").map_or(true, Value::is_object)
                || !a.get("mobility").map_or(true, |v| {
                    table(v, &|m: &Value| {
                        m.as_object().is_some_and(|m| m.iter().all(|(k, x)| matches!(k.as_str(), "speed" | "fly") && feet(x)))
                    })
                })
            {
                return unsupported("actor record");
            }
            // roster.start: a sustained spell's rounds, range, caster level and effects.
            if !a.get("sustain").map_or(true, |v| {
                table(v, &|x: &Value| {
                    // sheets.integer's default bounds: min..=100000.
                    let whole = |k: &str, min: i64| x.get(k).is_some_and(|n| is_int(n) && n.as_i64().is_some_and(|n| (min..=100000).contains(&n)));
                    x.is_object()
                        && whole("rounds", 1)
                        && whole("range", 0)
                        && (x.get("cl").is_none() || whole("cl", 0))
                        && x.get("effects").is_some_and(Value::is_array)
                })
            }) {
                return unsupported("sustain record");
            }
            // roster.start: a field's extent (non-negative finite points)
            // and rounds (sheets.integer from 1); begin_effects reads its
            // tags, an optional sphere radius and whether it centres on the
            // target. terrain.validate checks the zone it makes.
            if !a.get("fields").map_or(true, |v| {
                table(v, &|x: &Value| {
                    x.as_object().is_some_and(|m| {
                        m.keys().all(|k| matches!(k.as_str(), "half" | "rounds" | "tags" | "radius" | "target"))
                            && m.get("half").and_then(finite_point).is_some_and(|h| h.iter().all(|c| *c >= 0.0))
                            && m.get("rounds").is_some_and(|n| is_int(n) && n.as_i64().is_some_and(|n| (1..=100000).contains(&n)))
                            && m.get("tags").and_then(Value::as_array).is_some_and(|t| t.iter().all(Value::is_string))
                            && m.get("radius").map_or(true, Value::is_number)
                            && m.get("target").map_or(true, Value::is_boolean)
                    })
                })
            }) {
                return unsupported("field record");
            }
            if !a.get("standard").map_or(true, |s| s.as_array().is_some_and(|s| s.iter().all(Value::is_string))) {
                return unsupported("standard actions");
            }
            if !a.get("spells").map_or(true, |s| {
                s.as_object().is_some_and(|s| {
                    s.values().all(|x| {
                        x.as_object().is_some_and(|x| {
                            x.len() == 2 + usize::from(x.contains_key("armor_casting"))
                                && x.get("level").is_some_and(is_int)
                                && x.get("concentration").is_some_and(is_int)
                                && x.get("armor_casting").map_or(true, |v| v.as_object().is_some_and(|facts| {
                                    facts.len() == 3
                                        && matches!(facts.get("tradition").and_then(Value::as_str), Some("arcane" | "bard" | "divine"))
                                        && facts.get("somatic").is_some_and(Value::is_boolean)
                                        && facts.get("source").and_then(Value::as_str).is_some_and(|s| !py_blank(s))
                                }))
                        })
                    })
                })
            }) {
                return unsupported("spell record");
            }
            let (Some(id), Some(team)) = (a.get("id").and_then(Value::as_str), a.get("team").and_then(Value::as_str))
            else {
                return unsupported("actor id or team");
            };
            if !a
                .get("position")
                .and_then(Value::as_array)
                .is_some_and(|p| p.len() == 3 && p.iter().all(Value::is_number))
            {
                return unsupported("position");
            }
            ids.push(id.to_string());
            teams.push(team.to_string());
        }
        if teams.iter().all(|t| *t == teams[0]) {
            return unsupported("actors on one team");
        }
        if (1..n).any(|k| ids[..k].contains(&ids[k])) {
            return unsupported("duplicate actor ids");
        }
        // roster.start: shared hit points and shared pools.
        let mut hp_owner: Vec<usize> = (0..n).collect();
        let mut pool_owner: Vec<Map<String, Value>> = vec![Map::new(); n];
        for i in 0..n {
            let x = &state["actors"][i];
            if let Some(o) = x.get("shared_hp") {
                let Some(j) = o.as_str().and_then(|o| ids.iter().position(|y| y == o)) else {
                    return unsupported("shared HP owner");
                };
                if j == i || teams[j] != teams[i] || state["actors"][j].get("shared_hp").is_some() {
                    return unsupported("invalid HP owner");
                }
                let (a, b) = (&state["units"][i]["native"], &state["units"][j]["native"]);
                if ["hp", "max_hp", "nonlethal"].iter().any(|k| a[*k] != b[*k]) {
                    return unsupported("shared HP totals differ");
                }
                hp_owner[i] = j;
            }
            if let Some(sp) = x.get("shared_pools") {
                let Some(sp) = sp.as_object().filter(|m| m.values().all(Value::is_string)) else {
                    return unsupported("shared pool record");
                };
                for (k, o) in sp {
                    let Some(j) = o.as_str().and_then(|o| ids.iter().position(|y| y == o)) else {
                        return unsupported("shared pool record");
                    };
                    if j == i
                        || teams[j] != teams[i]
                        || state["actors"][j].get("shared_pools").is_some_and(|m| m.get(k).is_some())
                    {
                        return unsupported("invalid pool owner");
                    }
                    let (li, lj) = (&state["units"][i]["left"], &state["units"][j]["left"]);
                    let (pi, pj) = (&sh[i]["card"]["pools"], &sh[j]["card"]["pools"]);
                    if li.get(k).is_none() || lj.get(k).is_none() || pi.get(k).is_none() || pi.get(k) != pj.get(k) {
                        return unsupported("pool definitions differ");
                    }
                    if li[k] != lj[k] {
                        return unsupported("shared pool balances differ");
                    }
                    pool_owner[i].insert(k.clone(), json!(j));
                }
            }
        }
        // Summoned creatures (roster.start): one pending-or-later record per
        // creature declared summoned_by a teammate.
        let summoned: Vec<(String, String)> = state["actors"]
            .as_array()
            .into_iter()
            .flatten()
            .filter_map(|a| Some((a["id"].as_str()?.to_string(), a.get("summoned_by")?.clone())))
            .map(|(id, by)| (id, by.as_str().unwrap_or("").to_string()))
            .collect();
        for (id, by) in &summoned {
            let (Some(a), Some(b)) = (ids.iter().position(|x| x == id), ids.iter().position(|x| x == by)) else {
                return unsupported("summoned_by names no actor");
            };
            if a == b || teams[a] != teams[b] {
                return unsupported("summoned_by names no teammate");
            }
        }
        match state.get("summons") {
            None if summoned.is_empty() => {}
            Some(Value::Object(records)) if records.len() == summoned.len() => {
                for (id, by) in &summoned {
                    let Some(r) = records.get(id).and_then(Value::as_object) else {
                        return unsupported("summons record");
                    };
                    let st = r.get("state").and_then(Value::as_str).unwrap_or("");
                    let mut want: Vec<&str> = vec!["by", "state"];
                    match st {
                        "pending" => {}
                        "casting" | "failed" if !r.contains_key("until") => want.extend(["rule", "from", "duration"]),
                        "failed" | "active" | "dismissed" => want.extend(["rule", "from", "duration", "until"]),
                        _ => return unsupported("summons record"),
                    }
                    // SUMMON_CONCENTRATION: a held creature's release rounds,
                    // null once its caster stops concentrating.
                    if st != "pending" && r.contains_key("concentration") {
                        want.push("concentration");
                    }
                    let ints_ok = ["from", "duration", "until"].iter().all(|k| r.get(*k).map_or(true, is_int))
                        && r.get("concentration").map_or(true, |c| c.is_null() || (is_int(c) && c.as_i64().is_some_and(|n| n >= 0)));
                    let caster = ids.iter().position(|x| x == by).unwrap_or(0);
                    let spell_ok = r.get("rule").map_or(true, |rule| {
                        rule.as_str().is_some_and(|rule| state["actors"][caster]["spells"].get(rule).is_some())
                    });
                    if r.len() != want.len() || want.iter().any(|k| !r.contains_key(*k)) || r["by"] != json!(by)
                        || !ints_ok || !spell_ok
                    {
                        return unsupported("summons record");
                    }
                }
            }
            _ => return unsupported("summons record"),
        }
        // roster.Turn.record_activity's records, as roster.Turn.recent and
        // sensing.activity_kind read them.
        let activity = |r: &Value| {
            r.as_object().is_some_and(|r| {
                r.iter().all(|(k, v)| match k.as_str() {
                    "index" => is_int(v),
                    "feet" | "speed" => v.is_number(),
                    "combat" | "speaking" | "physical" | "silent" | "running" => v.is_boolean(),
                    _ => false,
                }) && (r.is_empty() || r.contains_key("index"))
            })
        };
        if !state.get("activity").map_or(true, |a| a.as_object().is_some_and(|a| a.values().all(activity))) {
            return unsupported("activity record");
        }
        // roster.Turn.notice and listen keep a bearing per observer.
        if !state.get("heard").map_or(true, |h| h.as_object().is_some_and(|h| h.values().all(Value::is_object))) {
            return unsupported("heard record");
        }
        // The sheets alone decide check_sheet, so kept sheets that passed
        // once are not checked again.
        let checked = CHECKED.with(|c| c.borrow().upgrade().is_some_and(|rc| Rc::ptr_eq(&rc, &sheets)));
        if !checked {
            for sheet in sh.as_array().into_iter().flatten() {
                Self::check_sheet(sheet)?;
            }
            CHECKED.with(|c| *c.borrow_mut() = Rc::downgrade(&sheets));
        }
        // Each dropped item belongs to an actor and names one of its forms.
        for (id, forms) in state.get("dropped").and_then(Value::as_object).into_iter().flatten() {
            let k = state["actors"].as_array().and_then(|l| l.iter().position(|x| x["id"] == json!(id)));
            let card = k.and_then(|k| sh.get(k)).map(|s| &s["card"]["forms"]);
            let known = |f: &String| card.is_some_and(|c| c.get(f.as_str()).is_some());
            if !forms.as_object().is_some_and(|m| m.keys().all(known)) {
                return unsupported("dropped items");
            }
        }
        for (k, unit) in state["units"].as_array().into_iter().flatten().enumerate() {
            Self::check_unit(unit)?;
            // abilities.unit and Turn.effect refuse an ability modifier
            // without its base score (and HD for Constitution); Dexterity
            // on a card without the score stands on its initiative
            // (score_modifiers, abilities.Turn.entangle).
            let card = &sh[k]["card"];
            let stand_in = !card.get("attributes").and_then(|a| a.get("dex")).is_some_and(is_int);
            for m in unit["mods"].as_array().into_iter().flatten() {
                let stat = m["stat"].as_str().unwrap_or("");
                if stand_in && (stat == "dex" || stat == "dex_set") {
                    score_modifiers(card, &unit["mods"], "dex")?;
                } else {
                    check_ability_mod(card, stat)?;
                }
            }
            if !unit.get("con_hp").map_or(true, Value::is_i64) {
                return unsupported("Constitution HP offset");
            }
            if !unit.get("tb_dr").map_or(true, Value::is_i64) {
                return unsupported("Toughness Bonus DR offset");
            }
            // roster.Turn.begin_effects: each sustained spell still running,
            // in the order it is resumed at the caster's turn start.
            if let Some(ongoing) = unit.get("ongoing") {
                let count = state["actors"].as_array().map_or(0, Vec::len) as u64;
                let sustain = &state["actors"][k]["sustain"];
                let ok = ongoing.as_array().is_some_and(|l| {
                    l.iter().all(|x| {
                        x.as_object().is_some_and(|x| {
                            x.len() == 3
                                && x.get("name").and_then(Value::as_str).is_some_and(|n| sustain.get(n).is_some())
                                && x.get("target").and_then(Value::as_u64).is_some_and(|j| j < count)
                                && x.get("left").is_some_and(|n| is_int(n) && n.as_i64().is_some_and(|n| n >= 1))
                        })
                    })
                });
                if !ok {
                    return unsupported("ongoing record");
                }
            }
            let pools = sh[k]["card"]["pools"].as_object();
            let left = unit["left"].as_object();
            if pools.map(|p| p.keys().collect::<Vec<_>>()) != left.map(|l| l.keys().collect::<Vec<_>>()) {
                return unsupported("pool balances other than the card's pools");
            }
            // Every form: a transition can reach any of them mid-turn
            // (abilities.Turn.form: a missing name reads as {}).
            let names: Vec<String> = sh[k]["card"]["forms"]
                .as_object()
                .map(|f| f.keys().cloned().collect())
                .unwrap_or_default();
            for form in sh[k]["card"]["forms"].as_object().into_iter().flat_map(|f| f.values()) {
                let form = form.as_object().expect("checked form record");
                if let Some(key) = form.keys().find(|key| !FORM_KEYS.contains(&key.as_str())) {
                    return unsupported(format!("form key {key}"));
                }
                let int = |key: &str| form.get(key).map_or(true, Value::is_i64);
                let boolean = |key: &str| form.get(key).map_or(true, Value::is_boolean);
                let text = |key: &str| form.get(key).map_or(true, Value::is_string);
                let named = |key: &str| {
                    form.get(key).map_or(true, |l| {
                        l.as_array().is_some_and(|l| l.iter().all(|n| n.as_str().is_some_and(|n| names.iter().any(|x| x == n))))
                    })
                };
                let ok = ["recovery", "defense", "dodge", "repeat", "spare_defense", "phase", "switch_hp"].iter().all(|k| int(k))
                    && ["critical_immune", "unbalanced", "free_hand", "switch_main"].iter().all(|k| boolean(k))
                    && ["limb", "item", "draw_action", "stow_action"].iter().all(|k| text(k))
                    && named("choices")
                    && named("grips")
                    && form.get("auto").map_or(true, |a| a.as_str().is_some_and(|a| names.iter().any(|x| x == a)))
                    && form.get("lost").map_or(true, |l| {
                        l.as_object().is_some_and(|l| l.values().all(|n| n.as_str().is_some_and(|n| names.iter().any(|x| x == n))))
                    })
                    && form.get("draw_action").map_or(true, |a| matches!(a.as_str(), Some("move" | "free" | "main")))
                    && form.get("stow_action").map_or(true, |a| matches!(a.as_str(), Some("move" | "free" | "main")));
                if !ok {
                    return unsupported("form numbers");
                }
            }
            Self::check_threat(&state["actors"][k], &sh[k]["rules"])?;
            // roster.start: requires_ground names scene abilities.
            let rules = &sh[k]["rules"];
            if state["actors"][k].get("requires_ground").and_then(Value::as_object).is_some_and(|g| g.keys().any(|r| rules.get(r).is_none())) {
                return unsupported("requires_ground names an unknown rule");
            }
            // roster.start: fields name scene abilities.
            if state["actors"][k].get("fields").and_then(Value::as_object).is_some_and(|g| g.keys().any(|r| rules.get(r).is_none())) {
                return unsupported("fields name an unknown rule");
            }
            // roster.start: a sustained spell is a scene ability cast as an
            // action, and its effects are checked like a rule's.
            if let Some(sustain) = state["actors"][k].get("sustain").and_then(Value::as_object) {
                let pools = sh[k]["card"]["pools"].as_object().cloned().unwrap_or_default();
                for (name, x) in sustain {
                    if !rules.get(name).is_some_and(|r| matches!(r["time"].as_str(), Some("main" | "swift"))) {
                        return unsupported("sustain record");
                    }
                    Self::check_effects(x["effects"].as_array().expect("checked sustain effects"), &pools, name)?;
                }
            }
        }
        if !state.get("fall_policy").map_or(true, |p| matches!(p.as_str(), Some("physical_d6" | "safe"))) {
            return unsupported("fall policy");
        }
        // The initiative timeline and held Ready actions (roster.Turn with clock).
        let timeline = state.get("timeline");
        if timeline.is_some() != state.get("held").is_some() {
            return unsupported("timeline without held actions");
        }
        let (i, round) = if let Some(tl) = timeline {
            let strings = |k: &str| -> Option<Vec<String>> {
                tl.get(k)?.as_array()?.iter().map(|x| x.as_str().map(String::from)).collect()
            };
            let (Some(tl_order), Some(pending)) = (strings("order"), strings("pending")) else {
                return unsupported("timeline record");
            };
            let ready = tl.get("ready").and_then(Value::as_object);
            if tl.as_object().map_or(0, Map::len) != 5
                || !tl.get("round").is_some_and(|r| is_int(r) && r.as_i64().is_some_and(|r| r >= 1))
                || tl.get("opened") != Some(&json!(false))
                || ready.is_none()
                || tl_order.len() != n
                || ids.iter().any(|x| !tl_order.contains(x))
                || pending.is_empty()
            {
                return unsupported("timeline record");
            }
            let held = match state["held"].as_object() {
                Some(h) => h,
                None => return unsupported("held actions"),
            };
            for (key, h) in held {
                let ok = ids.contains(key)
                    && h.as_object().is_some_and(|h| {
                        let n = h.len();
                        (n == 3 || (n == 4 && h.get("within").is_some_and(is_int)))
                            && ["against", "when", "action"].iter().all(|k| h.get(*k).is_some_and(Value::is_string))
                    })
                    && ready.and_then(|r| r.get(key)) == h.get("when");
                if !ok {
                    return unsupported("inconsistent Ready state");
                }
            }
            if ready.is_some_and(|r| r.keys().any(|k| !held.contains_key(k))) {
                return unsupported("inconsistent Ready state");
            }
            let first = ids.iter().position(|x| *x == pending[0]);
            match first {
                Some(k) => (k, tl["round"].as_i64().unwrap_or(1)),
                None => return unsupported("timeline record"),
            }
        } else {
            (order[(index % n as u64) as usize], 1 + (index / n as u64) as i64)
        };
        // Defender.__post_init__ normalisation.
        for k in 0..n {
            let native = &mut s["units"][k]["native"];
            if native["max_hp"].is_null() {
                native["max_hp"] = native["hp"].clone();
            }
            if native["incapacitated"] == json!(true) && native["critical_expires_after_own_turn"].is_null() {
                native["critical_expires_after_own_turn"] =
                    json!(native["own_turns_completed"].as_i64().unwrap_or(0) + 1);
            }
        }
        let mut watch = vec![None; n];
        for r in s.get("summons").and_then(Value::as_object).into_iter().flat_map(|m| m.values()) {
            if r["state"] == json!("casting") || held_record(r, round) {
                if let Some(k) = ids.iter().position(|x| Some(x.as_str()) == r["by"].as_str()) {
                    watch[k] = Some(Vec::new());
                }
            }
        }
        for (i, watched) in watch.iter_mut().enumerate() {
            let boon = &s["units"][i]["weapon_boon"];
            if boon["until"].as_i64().is_some_and(|end| end > round) && !boon["concentration"].is_null() {
                *watched = Some(Vec::new());
            }
        }
        let mut key_order = key_order;
        let sense_order = key_order.as_object_mut().and_then(|m| m.remove("senses"));
        let (summon_keys, summon_rules) = Turn::key_order(&s, sh, &ids, key_order)?;
        let senses = Turn::senses_in_order(&s, sh, n, sense_order)?;
        // roster.Turn.sensing_active: hearing, or a sense on any card or
        // actor (the sheets, actors and units counts agree).
        let sensing = s.get("hearing").is_some_and(truthy) || senses.iter().any(|x| !x.is_empty());
        Ok(Turn {
            s,
            sheets,
            n,
            rng,
            pair: None,
            entered_areas: Vec::new(),
            tumbling: Tumbling::default(),
            adaptive,
            cautious,
            tiers,
            caution,
            window: Map::new(),
            lock: false,
            paying_stride: false,
            pending_recovery: false,
            pending_expertise: None,
            purge_selection: None,
            flanking_pair: None,
            watch,
            carry: vec![0; n],
            soaked: vec![0; n],
            summon_keys,
            summon_rules,
            senses,
            sensing,
            partner: vec![None; n],
            hp_owner,
            pool_owner,
            self_actions: false,
            i,
            round,
            ids,
            target: None,
            events: Vec::new(),
            dice: Vec::new(),
            checkpoints: Vec::new(),
            started: None,
            entangled_first: Vec::new(),
            entangle_removed: Vec::new(),
            entangled_last: Vec::new(),
            capture: true,
            depth: 0,
            swift: false,
            trace,
            saw_parry: false,
            later_offsets: Vec::new(),
            last_blow: false,
            ops: Map::new(),
            declaration: None,
            moved: false,
            charge_attack: None,
            firing: None,
            hit_location: None,
        })
    }

    /// roster.Turn.senses for every actor: the card's senses, then the scene
    /// actor's (an actor sense replaces the card's of that name, keeping its
    /// place). roster.Turn.notice walks them in that order, which the
    /// kernel's sorted maps lose: key_order "senses" names it per actor.
    /// Without it, an actor with more than one sense is refused.
    fn senses_in_order(s: &Value, sheets: &Value, n: usize, order: Option<Value>) -> R<Vec<Vec<(String, Value)>>> {
        let order: Option<Vec<Vec<String>>> = match order {
            None => None,
            Some(v) => {
                let lists: Option<Vec<Vec<String>>> = v.as_array().and_then(|l| {
                    l.iter().map(|x| x.as_array().and_then(|x| x.iter().map(|k| k.as_str().map(String::from)).collect())).collect()
                });
                match lists {
                    Some(l) if l.len() == n => Some(l),
                    _ => return unsupported("key order"),
                }
            }
        };
        let mut out = Vec::with_capacity(n);
        for k in 0..n {
            let mut merged: Map<String, Value> =
                sheets[k]["card"].get("senses").and_then(Value::as_object).cloned().unwrap_or_default();
            for (name, spec) in s["actors"][k].get("senses").and_then(Value::as_object).into_iter().flatten() {
                merged.insert(name.clone(), spec.clone());
            }
            let names: Vec<String> = match &order {
                Some(o) => {
                    let mut want: Vec<&String> = merged.keys().collect();
                    let mut got: Vec<&String> = o[k].iter().collect();
                    want.sort();
                    got.sort();
                    if want != got {
                        return unsupported("key order");
                    }
                    o[k].clone()
                }
                None if merged.len() > 1 => return unsupported("sense order"),
                None => merged.keys().cloned().collect(),
            };
            out.push(names.into_iter().map(|name| {
                let spec = merged[&name].clone();
                (name, spec)
            }).collect());
        }
        Ok(out)
    }

    /// The turn request's "key_order": the reference's order of the
    /// `summons` mapping and of each sheet's summoning rules. roster walks
    /// `summons` in insertion order (which pending creature a casting
    /// takes, and the order of arrivals and Concentration checks). A summon
    /// effect that does not name the rule that fired takes the sheet's first
    /// summoning rule. Without "summons", the order is roster.start's (actor
    /// order); without "summon_rules", such an effect on a sheet with more
    /// than one summoning rule cannot summon.
    fn key_order(s: &Value, sheets: &Value, ids: &[String], order: Value) -> R<(Vec<String>, Option<Vec<Vec<String>>>)> {
        let names = |v: &Value| -> Option<Vec<String>> {
            v.as_array()?.iter().map(|x| x.as_str().map(String::from)).collect()
        };
        let order = match order {
            Value::Null => Map::new(),
            Value::Object(m) if m.keys().all(|k| matches!(k.as_str(), "summons" | "summon_rules")) => m,
            _ => return unsupported("key order"),
        };
        let mut present: Vec<String> =
            s.get("summons").and_then(Value::as_object).map(|m| m.keys().cloned().collect()).unwrap_or_default();
        let keys = match order.get("summons") {
            None => {
                present.sort_by_key(|k| ids.iter().position(|x| x == k));
                present
            }
            Some(v) => {
                let Some(keys) = names(v) else {
                    return unsupported("key order");
                };
                let mut sorted = keys.clone();
                sorted.sort();
                present.sort();
                if sorted != present {
                    return unsupported("key order");
                }
                keys
            }
        };
        let rules = match order.get("summon_rules") {
            None => None,
            Some(v) => {
                let lists: Option<Vec<Vec<String>>> = v.as_array().and_then(|l| l.iter().map(names).collect());
                let Some(lists) = lists else {
                    return unsupported("key order");
                };
                if lists.len() != ids.len() {
                    return unsupported("key order");
                }
                for (k, list) in lists.iter().enumerate() {
                    let mut want: Vec<String> = sheets[k]["rules"]
                        .as_object()
                        .map(|r| {
                            r.iter()
                                .filter(|(_, r)| {
                                    r["effects"].as_array().is_some_and(|x| x.iter().any(|x| x["op"] == json!("summon")))
                                })
                                .map(|(n, _)| n.clone())
                                .collect()
                        })
                        .unwrap_or_default();
                    let mut got = list.clone();
                    want.sort();
                    got.sort();
                    if want != got {
                        return unsupported("key order");
                    }
                }
                Some(lists)
            }
        };
        Ok((keys, rules))
    }

    fn check_sheet(sheet: &Value) -> R<()> {
        let card = match sheet.get("card").and_then(Value::as_object) {
            Some(c) => c,
            None => return unsupported("sheet without a card"),
        };
        if let Some(k) = card.keys().find(|k| !CARD_KEYS.contains(&k.as_str())) {
            return unsupported(format!("card key {k}"));
        }
        if let Some(senses) = card.get("senses") {
            // roster.Turn.notice, listen, sense_locates and sense_sees read
            // them; any sense also turns on the activity record.
            if !valid_senses(senses) {
                return unsupported("card senses");
            }
        }
        if card.get("noncombat").is_some_and(|v| !valid_noncombat(v)) {
            return unsupported("card noncombat");
        }
        if !card.get("sr").map_or(true, |v| is_int(v) && v.as_i64().is_some_and(|v| v >= 0)) {
            return unsupported("spell resistance other than a whole number");
        }
        let ints = |v: &Value| v.as_object().is_some_and(|m| m.values().all(is_int));
        let strings = |v: &Value| v.as_array().is_some_and(|l| l.iter().all(Value::is_string));
        let int_or_null = |v: &Value| v.is_null() || is_int(v);
        let typed = card.get("attributes").map_or(true, ints)
            && card.get("classes").map_or(true, ints)
            && card.get("warblade_features").map_or(true, strings)
            && card.get("effect_immunities").map_or(true, strings)
            // abilities DEATHBLOW: an ability of the card with a melee profile strike.
            && card.get("deathblow").map_or(true, |d| {
                d.as_str().and_then(|d| card.get("abilities")?.get(d)).and_then(|a| a["effects"].as_array()).is_some_and(|fx| {
                    fx.iter().any(|x| x["op"] == json!("profile") && x.get("ranged") != Some(&json!(true)))
                })
            })
            && card.get("type").map_or(true, creature_type)
            && card.get("alignment").map_or(true, alignment_name)
            && card.get("dr_bypass").map_or(true, |l| {
                l.as_str().and_then(dr_label).is_some() && !card.contains_key("armour")
            })
            && card.get("natural_limits").map_or(true, Value::is_boolean)
            && card.get("free_hand").map_or(true, Value::is_boolean)
            && card.get("dodge").map_or(true, int_or_null)
            && card.get("repeat").map_or(true, is_int)
            && card.get("basic_move").map_or(true, |v| v.as_u64().is_some())
            && card.get("dex_denial_loss").map_or(true, int_or_null)
            && card.get("stunned_dex_loss").map_or(true, is_int)
            && card.get("max_dex").map_or(true, is_int)
            && card.get("armor_bonus").map_or(true, is_int)
            && card.get("armor_check_penalty").map_or(true, is_int)
            && card.get("armor_spell_failure").map_or(true, |v| {
                card.get("armor_category").is_some() && v.as_i64().is_some_and(|n| (0..=100).contains(&n))
            })
            && card.get("armor_category").map_or(true, |v| matches!(v.as_str(), Some("light" | "medium" | "heavy")))
            && card.get("armor_proficiency").map_or(true, |v| v.as_object().is_some_and(|o| o.iter().all(|(key, record)| {
                matches!(key.as_str(), "light" | "medium" | "heavy") &&
                record.as_object().is_some_and(|r| r.len() == 2 &&
                    r.get("trained").is_some_and(Value::is_boolean) &&
                    r.get("source").and_then(Value::as_str).is_some_and(|s| !s.trim().is_empty()))
            })))
            && card.get("armor_nonproficiency").map_or(true, is_int)
            && card.get("equipped_armour").map_or(true, Value::is_string)
            && card.get("damage_scale").map_or(true, |v| is_int(v) && v.as_i64().is_some_and(|n| n >= 1))
            // abilities.validate: critical_damage {levels 10, hp_per_level}, HP above the line.
            && card.get("critical_damage").map_or(true, |spec| {
                spec.as_object().is_some_and(|o| {
                    o.len() == 2 + usize::from(o.contains_key("table")) && o.contains_key("levels") && o.contains_key("hp_per_level")
                })
                    && spec.get("table").map_or(true, |t| matches!(t.as_str(), Some("creature" | "vehicle")))
                    && spec["levels"].as_i64() == Some(10) && is_int(&spec["levels"])
                    && is_int(&spec["hp_per_level"]) && spec["hp_per_level"].as_i64().is_some_and(|n| n >= 1)
                    && is_int(&card["hp"])
                    && card["hp"].as_i64().is_some_and(|hp| hp > 10 * spec["hp_per_level"].as_i64().unwrap_or(0))
            })
            && card.get("unnatural_multipliers").map_or(true, |m| {
                m.as_object().is_some_and(|m| {
                    m.iter().all(|(k, v)| matches!(k.as_str(), "s" | "t") && v.as_i64().is_some_and(|n| n >= 2) && is_int(v))
                })
            })
            && card.get("characteristics").map_or(true, |c| {
                c.as_object().is_some_and(|c| {
                    c.iter().all(|(k, v)| CHARACTERISTICS.contains(&k.as_str()) && is_int(v) && v.as_i64().is_some_and(|v| v >= 0))
                })
            })
            && {
                let points = card.get("armour").and_then(|a| a.get("points")).unwrap_or(&Value::Null);
                let body = points.as_i64().or_else(|| points["body"].as_i64()).unwrap_or(0);
                let mut other = card.get("dr").and_then(Value::as_i64).unwrap_or(0).saturating_sub(body);
                ["unnatural_toughness", "daemonic_toughness"].iter().filter_map(|k| card.get(*k)).all(|v| {
                    let Some(r) = v.as_object() else { return false; };
                    let Some(bonus) = r.get("bonus").and_then(Value::as_i64).filter(|n| (0..=other).contains(n))
                        else { return false; };
                    other -= bonus;
                    r.len() == 2 && r.get("source").and_then(Value::as_str).is_some_and(|s| !py_blank(s))
                })
            }
            && card.get("armour").and_then(|a| a.get("warp_warded")).map_or(true, Value::is_boolean)
            && card.get("fate").map_or(true, |f| is_int(f) && f.as_i64().is_some_and(|f| (0..=100).contains(&f)))
            && card.get("reactions").map_or(true, is_int)
            && card.get("per_swing_power_cap").map_or(true, int_or_null)
            && card.get("survival_pool").map_or(true, |p| p.as_str().is_some_and(|p| card["pools"].get(p).is_some()))
            && card.get("fatigue_attack_ladder").map_or(true, |l| l.as_array().is_some_and(|l| !l.is_empty() && l.iter().all(is_int)))
            && card.get("resistance").map_or(true, |r| {
                r.as_object().is_some_and(|r| r.values().all(|v| is_int(v) || v == &json!("immune")))
            })
            && card.get("half_damage").map_or(true, |r| {
                r.as_array().is_some_and(|kinds| kinds.iter().enumerate().all(|(i, v)| {
                    v.as_str().is_some_and(|k| RESIST_ENERGIES.contains(&k)) && !kinds[..i].contains(v)
                }))
            })
            && card.get("save_context").map_or(true, |c| c.as_object().is_some_and(|c| c.values().all(ints)))
            && card.get("contests").map_or(true, |c| {
                c.as_object().is_some_and(|c| {
                    c.values().all(|d| {
                        d["attention"].is_i64()
                            && d["defense"].is_i64()
                            && d.get("reroll_pool").map_or(true, |p| p.as_str().is_some_and(|p| card["pools"].get(p).is_some()))
                    })
                })
            })
            && card.get("lethal_triggers").map_or(true, |t| {
                t.as_object().is_some_and(|t| {
                    t.values().all(|x| x["pool"].as_str().is_some_and(|p| card["pools"].get(p).is_some()))
                })
            });
        if !typed {
            return unsupported("card record");
        }
        let pools = match card.get("pools").and_then(Value::as_object) {
            Some(p) => p,
            None => return unsupported("resource pools"),
        };
        for pool in pools.values() {
            let ok = pool.as_object().is_some_and(|p| {
                p.keys().all(|k| matches!(k.as_str(), "max" | "reset" | "regen" | "current" | "reset_source"))
                    && p.get("max").is_some_and(is_int)
                    && p.get("reset").map_or(true, Value::is_string)
                    && p.get("regen").map_or(true, is_int)
                    && p.get("current").map_or(true, is_int)
            });
            if !ok {
                return unsupported("resource pool record");
            }
        }
        // Forms: only the active one is read (its keys are checked with the unit).
        if !card.get("forms").map_or(true, |f| f.as_object().is_some_and(|f| f.values().all(Value::is_object))) {
            return unsupported("form record");
        }
        // A card may omit touch AC (the 5e translation does); a touch
        // attack against it is then refused where the reference would fail.
        if !card.get("touch").map_or(true, is_int) {
            return unsupported("touch AC");
        }
        // abilities.unit copies traits into the native record at roster.start
        // only; the turn reads the native flags (abilities.validate shape).
        let traits_ok = card.get("traits").map_or(true, |t| {
            t.as_object().is_some_and(|t| {
                t.iter().all(|(k, v)| ["no_brain", "no_head", "no_neck", "critical_immune"].contains(&k.as_str()) && v.is_boolean())
            })
        });
        if !traits_ok {
            return unsupported("native traits");
        }
        if !card.get("bab").is_some_and(Value::is_i64) {
            return unsupported("base attack bonus");
        }
        let rules = match sheet.get("rules").and_then(Value::as_object) {
            Some(r) => r,
            None => return unsupported("sheet without rules"),
        };
        let policy = match card.get("policy").and_then(Value::as_array) {
            Some(p) => p,
            None => return unsupported("card without a policy"),
        };
        for name in policy {
            if !name.as_str().is_some_and(|n| rules.contains_key(n)) {
                return unsupported("policy names an unknown rule");
            }
        }
        if let Some(checks) = sheet.get("feat_checks") {
            if !checks.as_array().is_some_and(|c| {
                c.iter().all(|r| r.get("name").is_some_and(Value::is_string) && r.get("status").is_some())
            }) {
                return unsupported("feat check record");
            }
        }
        for (name, rule) in rules {
            let rule = match rule.as_object() {
                Some(r) => r,
                None => return unsupported(format!("rule {name}")),
            };
            if let Some(k) = rule.keys().find(|k| !RULE_KEYS.contains(&k.as_str())) {
                return unsupported(format!("rule key {k} on {name}"));
            }
            // abilities.validate checks prerequisites when the sheet compiles;
            // the turn never reads them, so only their shape is checked.
            let named = |d: &Value| d.as_str().is_some_and(|d| d != name && rules.get(d).is_some());
            if !rule.get("requires").map_or(true, |r| r.as_array().is_some_and(|r| r.iter().all(named))) {
                return unsupported(format!("rule requires on {name}"));
            }
            for k in ["manual", "verbal", "needs_sight", "full_round", "melee_attack_action", "living_self"] {
                if !rule.get(k).map_or(true, Value::is_boolean) {
                    return unsupported(format!("rule flag {k} on {name}"));
                }
            }
            if !rule.get("provokes").map_or(true, Value::is_string) {
                return unsupported(format!("provoking action on {name}"));
            }
            let costs_ok = rule.get("cost").map_or(true, |c| {
                c.as_object().is_some_and(|c| {
                    c.iter().all(|(k, n)| pools.contains_key(k) && is_int(n) && n.as_i64().is_some_and(|n| n >= 0))
                })
            });
            if !costs_ok {
                return unsupported(format!("cost on {name}"));
            }
            if !rule.get("cooldown").map_or(true, |c| is_int(c) && c.as_i64().is_some_and(|c| c >= 0)) {
                return unsupported(format!("cooldown on {name}"));
            }
            // abilities.validate_recharge: {"roll": dice, "min": n >= 1} or {"rounds": dice}.
            let dice = |d: Option<&Value>| d.and_then(Value::as_str).is_some_and(|d| parse_dice(d).is_some());
            let recharge_ok = rule.get("recharge").map_or(true, |r| {
                r.as_object().is_some_and(|r| match r.len() {
                    2 => dice(r.get("roll")) && r.get("min").is_some_and(|m| is_int(m) && m.as_i64().is_some_and(|m| m >= 1)),
                    1 => dice(r.get("rounds")),
                    _ => false,
                })
            });
            if !recharge_ok || (rule.get("recharge").is_some() && rule.get("cooldown").is_some_and(|c| c != &json!(0))) {
                return unsupported(format!("recharge on {name}"));
            }
            if !rule.get("prepared").map_or(true, Value::is_boolean) {
                return unsupported(format!("prepared on {name}"));
            }
            if rule.get("ready_time").is_some() && rule.get("seconds").is_none() {
                return unsupported(format!("multi-second casting on {name}"));
            }
            // abilities.validate_seconds: a main action of 2 to 3600 seconds.
            if let Some(n) = rule.get("seconds") {
                let ok = is_int(n)
                    && n.as_i64().is_some_and(|n| (2..=3600).contains(&n))
                    && rule.get("time") == Some(&json!("main"))
                    && (!rule.get("full_round").is_some_and(truthy)
                        || rule.get("ready_time").is_some_and(truthy))
                    && rule.get("ready_time").map_or(true, Value::is_boolean)
                    && rule.get("cast_concentration").map_or(true, |c| {
                        c.as_object().is_some_and(|c| {
                            c.len() == 2
                                && c.get("bonus").is_some_and(is_int)
                                && c.get("spell_level").is_some_and(|l| {
                                    is_int(l) && l.as_i64().is_some_and(|l| (0..=10).contains(&l))
                                })
                        }) && !rule.get("ready_time").is_some_and(truthy)
                    });
                if !ok {
                    return unsupported(format!("multi-second casting on {name}"));
                }
            }
            if rule.get("cast_concentration").is_some() && rule.get("seconds").is_none() {
                return unsupported(format!("multi-second casting on {name}"));
            }
            if !rule.get("time").and_then(Value::as_str).is_some_and(|t| RULE_TIMES.contains(&t))
                // abilities.validate: a follow-up after a hit or a Parry is free.
                || (matches!(rule["time"].as_str(), Some("hit" | "parried")) && rule.get("free") != Some(&json!(true)))
            {
                return unsupported(format!("rule timing on {name}"));
            }
            if !rule.get("fatigue").map_or(true, |f| f.as_u64().is_some())
                || !rule.get("max_current_hp").map_or(true, |f| f.as_u64().is_some_and(|f| f >= 1))
            {
                return unsupported(format!("rule numbers on {name}"));
            }
            let effects = match rule.get("effects").and_then(Value::as_array) {
                Some(effects) if !effects.is_empty() => effects,
                _ => return unsupported(format!("rule {name} without effects")),
            };
            Self::check_effects(effects, pools, name)?;
        }
        Ok(())
    }

    /// abilities.validate_effect over one effect list (a rule's, or a
    /// sustained spell's, roster.start): nested profiles are checked like the list's own.
    fn check_effects(effects: &[Value], pools: &Map<String, Value>, name: &str) -> R<()> {
            // Effects nested in on_hit, contact and checks are checked like the
            // list's own, at abilities.validate_effect's depth.
            let mut queue: Vec<(&Value, usize)> = effects.iter().map(|e| (e, 0)).collect();
            // Queue positions of the bare cancels nested in a spell roll.
            let mut blocking: Vec<usize> = Vec::new();
            let mut next = 0;
            while next < queue.len() {
            let (e, depth) = queue[next];
            next += 1;
            let e = match e.as_object() {
                Some(e) if e.get("op").is_some_and(Value::is_string) => e,
                _ => return unsupported(format!("effect on {name}")),
            };
            let op = e.get("op").and_then(Value::as_str).unwrap_or("");
            if depth >= 5 {
                return unsupported(format!("effects nested too deeply on {name}"));
            }
            // abilities.blocking_cancel: a bare cancel nested in a spell roll
            // (native_check) is a GURPS Blocking spell, the one nesting allowed.
            let nested_ok = blocking.contains(&(next - 1));
            if depth > 0 && !nested_ok && matches!(op, "pass" | "reroll" | "replace_ac" | "dodge_ac" | "cancel" | "guard") {
                return unsupported(format!("nested {op} on {name}"));
            }
            match Some(op) {
                Some("frighten") => {
                    let valid = e.len() == 5 && e.get("target") == Some(&json!("other"))
                        && e.get("save") == Some(&json!("will")) && e.get("dc").is_some_and(is_int)
                        && e.get("radius").and_then(Value::as_u64).is_some_and(|r| r > 0);
                    if !valid {
                        return unsupported(format!("effect on {name}"));
                    }
                    continue;
                }
                Some("check" | "native_check" | "opposed") => {
                    let number = |k: &str| e.get(k).is_some_and(is_int);
                    let ok = e.get("target").map_or(true, |t| t == "self")
                        && e.get("modifier").map_or(true, is_int)
                        && e.get("max_range").map_or(true, |v| {
                            op == "native_check" && depth == 0 && v.as_u64().is_some()
                        })
                        && e.get("context").map_or(true, |v| {
                            (op != "opposed" && v == "night_visual_perception")
                                || (op == "native_check" && matches!(v.as_str(),
                                    Some("nonpenetrating_toxin_or_disease" | "olfactory_fear" | "fettered_focus")))
                        })
                        && match op {
                            "check" => number("dc"),
                            "opposed" => number("opponent"),
                            _ => number("skill"),
                        };
                    let Some(subs) = e.get("effects").and_then(Value::as_array).filter(|_| ok) else {
                        return unsupported(format!("{op} record on {name}"));
                    };
                    for s in subs {
                        if op == "native_check" && *s == json!({"op": "cancel"}) {
                            blocking.push(queue.len());
                        }
                        queue.push((s, depth + 1));
                    }
                    continue;
                }
                Some("test") => {
                    // abilities.validate_test.
                    let modifier_ok = |v: Option<&Value>| v.map_or(true, |m| is_int(m) && m.as_i64().is_some_and(|m| (-200..=200).contains(&m)));
                    let lists_ok = ["effects", "fail"].iter().all(|k| e.get(*k).map_or(true, Value::is_array));
                    let opposed_ok = e.get("opposed").map_or(true, |o| {
                        o.as_object().is_some_and(|o| {
                            o.keys().all(|k| matches!(k.as_str(), "stat" | "modifier" | "kind"))
                                && o.get("stat").and_then(Value::as_str).is_some_and(|k| CHARACTERISTICS.contains(&k))
                                && modifier_ok(o.get("modifier"))
                                && o.get("kind").map_or(true, test_kind)
                        }) && e.get("target").map_or(true, |t| t == "self")
                    });
                    let ok = e.keys().all(|k| matches!(k.as_str(), "op" | "target" | "stat" | "modifier" | "kind" | "dos"
                            | "effects" | "fail" | "degrees" | "fail_degrees" | "opposed" | "fail_on" | "retest" | "max_range"))
                        && (e.get("retest").is_none() || retest_ok(&Value::Object(e.clone())))
                        && e.get("max_range").map_or(true, |v| {
                            (e.get("kind") == Some(&json!("focus_power")) || e.get("kind") == Some(&json!("flame")))
                                && v.as_i64().is_some_and(|n| (1..=100000).contains(&n))
                        })
                        && e.get("fail_on").map_or(true, |f| is_int(f) && f.as_i64().is_some_and(|f| (2..=100).contains(&f)))
                        && e.get("target").map_or(true, |t| t == "self" || t == "other")
                        && e.get("stat").and_then(Value::as_str).is_some_and(|k| CHARACTERISTICS.contains(&k))
                        && modifier_ok(e.get("modifier"))
                        && e.get("kind").map_or(true, test_kind)
                        && e.get("dos").map_or(true, |d| d == "tens" || d == "plus_one")
                        && ["effects", "fail", "degrees", "fail_degrees"].iter().any(|k| e.get(*k).is_some())
                        && lists_ok
                        && ["degrees", "fail_degrees"].iter().all(|k| e.get(*k).map_or(true, tiers_ok))
                        && opposed_ok;
                    if !ok {
                        return unsupported(format!("test record on {name}"));
                    }
                    for k in ["effects", "fail"] {
                        queue.extend(e.get(k).and_then(Value::as_array).into_iter().flatten().map(|s| (s, depth + 1)));
                    }
                    for k in ["degrees", "fail_degrees"] {
                        for t in e.get(k).and_then(Value::as_array).into_iter().flatten() {
                            queue.extend(t["effects"].as_array().into_iter().flatten().map(|s| (s, depth + 1)));
                        }
                    }
                    continue;
                }
                Some("power_roll") => {
                    // abilities.validate_power_roll.
                    let dice_ok = e.get("dice").and_then(Value::as_str).and_then(parse_dice).is_some_and(|d| d.2 == 0)
                        && e.get("dice").and_then(Value::as_str).is_some_and(|d| !d.contains(['+', '-']));
                    let ok = e.keys().all(|k| matches!(k.as_str(), "op" | "target" | "dice" | "bonus" | "threshold" | "step"
                            | "effects" | "fail" | "degrees"))
                        && e.get("target").map_or(true, |t| t == "self")
                        && dice_ok
                        && e.get("bonus").map_or(true, |b| is_int(b) && b.as_i64().is_some_and(|b| (0..=100).contains(&b)))
                        && e.get("threshold").is_some_and(|t| is_int(t) && t.as_i64().is_some_and(|t| (1..=1000).contains(&t)))
                        && (e.get("effects").is_some() || e.get("degrees").is_some())
                        && ["effects", "fail"].iter().all(|k| e.get(*k).map_or(true, Value::is_array))
                        && e.get("degrees").is_some() == e.get("step").is_some()
                        && e.get("step").map_or(true, |t| is_int(t) && t.as_i64().is_some_and(|t| (1..=100).contains(&t)))
                        && e.get("degrees").map_or(true, tiers_ok);
                    if !ok {
                        return unsupported(format!("power_roll record on {name}"));
                    }
                    for k in ["effects", "fail"] {
                        queue.extend(e.get(k).and_then(Value::as_array).into_iter().flatten().map(|s| (s, depth + 1)));
                    }
                    for t in e.get("degrees").and_then(Value::as_array).into_iter().flatten() {
                        queue.extend(t["effects"].as_array().into_iter().flatten().map(|s| (s, depth + 1)));
                    }
                    continue;
                }
                Some("quick_contest") => {
                    // abilities.validate_quick_contest.
                    let ok = e.keys().all(|k| QUICK_CONTEST_KEYS.contains(&k.as_str()))
                        && e.get("target") == Some(&json!("other"))
                        && e.get("skill").is_some_and(is_int)
                        && e.get("max_range").map_or(true, |v| depth == 0 && v.as_u64().is_some())
                        && e.get("modifier").map_or(true, is_int)
                        && e.get("resisted_ability").map_or(true, Value::is_boolean)
                        && e.get("resist_modifier").map_or(true, is_int)
                        && e.get("resist").and_then(Value::as_str).is_some_and(|r| RESIST.contains(&r));
                    let Some(subs) = e.get("effects").and_then(Value::as_array).filter(|_| ok) else {
                        return unsupported(format!("quick_contest record on {name}"));
                    };
                    queue.extend(subs.iter().map(|s| (s, depth + 1)));
                    continue;
                }
                Some("profile") => {}
                Some("weapon_boon") => {
                    if depth != 0 {
                        return unsupported("a weapon boon must be cast directly");
                    }
                    let extras = usize::from(e.contains_key("hit_effect")) + usize::from(e.contains_key("mind_affecting"));
                    if e.len() != 6 + extras || !valid_boon_damage(e)
                        || !e.get("rounds").and_then(Value::as_i64).is_some_and(|n| (1..=10).contains(&n)) {
                        return unsupported("weapon boon effect");
                    }
                    continue;
                }
                // Turn::energy refuses a shape it does not resolve when it fires.
                Some("energy") => {
                    // abilities DAMAGED: effects that follow a damaging packet.
                    if let Some(subs) = e.get("damaged") {
                        let Some(subs) = subs.as_array().filter(|l| !l.is_empty() && e.get("target") == Some(&json!("other"))) else {
                            return unsupported(format!("damaged effects on {name}"));
                        };
                        queue.extend(subs.iter().map(|s| (s, depth + 1)));
                    }
                    if let Some(hit) = e.get("ffg_hit") {
                        if hit.as_object().is_none_or(|r| {
                            r.len() != 2 + ["fatigue_pen", "knockback", "felling", "snare", "psychic", "ignore_armour", "stun_test"].iter().filter(|k| r.contains_key(**k)).count()
                                || !r.get("pen").and_then(Value::as_i64).is_some_and(|p| (0..=100000).contains(&p))
                                || !matches!(r.get("location").and_then(Value::as_str), Some("body" | "head" | "rolled"))
                                || r.get("fatigue_pen").is_some_and(|v| !v.is_boolean())
                                || r.get("psychic").is_some_and(|v| !v.is_boolean())
                                || r.get("ignore_armour").is_some_and(|v| !matches!(v.as_str(), Some("all" | "mundane")))
                                || r.get("stun_test").is_some_and(|v| v.as_object().is_none_or(|stun| {
                                    stun.len() != 2 || !matches!(stun.get("kind").and_then(Value::as_str), Some("shocking" | "concussive" | "psychic_scream_stun"))
                                        || !stun.get("modifier").and_then(Value::as_i64).is_some_and(|n| (-200..=0).contains(&n))
                                }))
                                || r.get("felling").is_some_and(|v| !v.as_i64().is_some_and(|n| (0..=100000).contains(&n)))
                                || r.get("snare").is_some_and(|v| !v.as_i64().is_some_and(|n| (0..=10000).contains(&n)))
                                || r.get("knockback").is_some_and(|v| {
                                    e.get("kind") != Some(&json!("impact")) || v.as_object().is_none_or(|move_spec| {
                                        move_spec.len() != 1 || !move_spec.get("large_target_exception").is_some_and(Value::is_boolean)
                                    })
                                })
                        }) || e.get("target") != Some(&json!("other"))
                            || !matches!(e.get("kind").and_then(Value::as_str), Some("impact" | "energy" | "rending" | "explosive")) {
                            return unsupported("invalid 40K focus hit");
                        }
                    }
                    continue;
                }
                // An unknown skill or ability check is refused here
                // (mod_stat); other stats are resolved, or refused, by
                // Turn::effect.
                Some("mod") => {
                    let stat = e.get("stat").and_then(Value::as_str).unwrap_or("");
                    if stat.starts_with("skill.") || stat.starts_with("check.") || stat.starts_with("spell_") {
                        mod_stat(stat)?;
                    }
                    if matches!(stat, "optical_darkvision" | "optical_infravision" | "night_visual_spot" | "night_visual_vision"
                        | "sealed_toxin_disease_ht" | "olfactory_fright_will"
                        | "night_visual_percentile" | "photon_flash_immune")
                        && !e.get("value").and_then(Value::as_i64).is_some_and(|v| v > 0) {
                        return unsupported(format!("{stat} modifier on {name}"));
                    }
                    continue;
                }
                Some("summon") => {
                    // abilities.validate_effect: SUMMON_COUNT (int or dice)
                    // and SUMMON_CONCENTRATION (release rounds).
                    let count_ok = e.get("count").map_or(true, |c| match c {
                        // The lowest roll must bring a creature.
                        Value::String(x) => parse_dice(x).is_some_and(|(n, _, k)| n + k >= 1),
                        c => is_int(c) && c.as_i64().is_some_and(|n| n >= 1),
                    });
                    let linger_ok = e.get("concentration").map_or(true, |c| is_int(c) && c.as_i64().is_some_and(|n| n >= 0));
                    if e.keys().any(|k| !matches!(k.as_str(), "op" | "duration" | "count" | "concentration"))
                        || !count_ok
                        || !linger_ok
                    {
                        return unsupported(format!("summon record on {name}"));
                    }
                    continue;
                }
                // abilities.validate_area: a sphere, its rounds and origin, and
                // the damage or modifiers it applies to each creature in it.
                Some("area") => {
                    let whole = |k: &str| e.get(k).is_some_and(|v| is_int(v) && v.as_i64().is_some_and(|n| n >= 1));
                    // With no effects, a cloud: at least one tag, no pulse, and
                    // nothing that acts on entry or moves it.
                    let cloud = e.get("tags").and_then(Value::as_array).is_some_and(|t| !t.is_empty())
                        && ["pulse", "enter", "drift", "seek"].iter().all(|k| e.get(*k).is_none());
                    let subs = e.get("effects").and_then(Value::as_array).filter(|l| {
                        (!l.is_empty() || cloud)
                            && l.iter().all(|x| {
                                x.get("target") == Some(&json!("other"))
                                    && matches!(x.get("op").and_then(Value::as_str), Some("energy" | "mod" | "entangle"))
                                    && ["radius", "cone", "line", "packets", "max_range", "reflect_tag"].iter().all(|k| x.get(*k).is_none())
                            })
                    });
                    let ok = e.keys().all(|k| {
                        matches!(
                            k.as_str(),
                            "op" | "target" | "radius" | "rounds" | "center" | "effects" | "tags" | "max_range" | "pulse" | "enter" | "drift" | "seek"
                        )
                    }) && whole("radius")
                        && e.get("pulse").map_or(true, |p| p == "owner" || p == "occupant")
                        && e.get("enter").map_or(true, |p| p == "each" || p == "turn")
                        && e.get("drift").map_or(true, |_| whole("drift"))
                        && e.get("seek").map_or(true, |_| whole("seek"))
                        && !(e.contains_key("drift") && e.contains_key("seek"))
                        && (!e.contains_key("drift") || e.get("center") == Some(&json!("other")))
                        && whole("rounds")
                        && e.get("target") == Some(&json!("other"))
                        && e.get("center").map_or(true, |c| c == "self" || c == "other")
                        && e.get("max_range").map_or(true, |_| whole("max_range"))
                        && e.get("tags").map_or(true, |t| {
                            t.as_array().is_some_and(|t| t.iter().all(|x| x.as_str().is_some_and(|x| !x.is_empty())))
                        });
                    let Some(subs) = subs.filter(|_| ok) else {
                        return unsupported(format!("area record on {name}"));
                    };
                    queue.extend(subs.iter().map(|s| (s, depth + 1)));
                    continue;
                }
                // abilities.validate_entangle: the condition, or a grapple by
                // an effect with its pulse.
                Some("entangle") => {
                    if !entangle_shape(e) {
                        return unsupported(format!("entangle record on {name}"));
                    }
                    if let Some(p) = e.get("pulse") {
                        queue.push((p, depth + 1));
                    }
                    continue;
                }
                // Every other op is resolved, or refused, by Turn::effect.
                _ => continue,
            }
            for k in ["ranged", "touch", "fury", "shoot_into_melee", "precise_shot"] {
                if !e.get(k).map_or(true, Value::is_boolean) {
                    return unsupported(format!("profile flag {k} on {name}"));
                }
            }
            if !e.get("max_range").map_or(true, Value::is_number)
                || !e.get("damage_kind").map_or(true, Value::is_string)
                || !e.get("ray_cl").map_or(true, is_int)
                || !e.get("deceptive").map_or(true, is_int)
            {
                return unsupported(format!("ranged profile numbers on {name}"));
            }
            if !e.get("killing_blow").map_or(true, |k| k == &json!(true) || k == &json!("heroic"))
                || !e.get("armour_piercing").map_or(true, |n| n.as_u64().is_some_and(|n| n >= 1))
            {
                return unsupported(format!("killing blow or armour piercing on {name}"));
            }
            if !e.get("scale_vs").map_or(true, |s| {
                s.as_object().is_some_and(|o| {
                    o.len() == 2
                        && o.get("immunity").and_then(Value::as_str).is_some_and(|t| !t.is_empty())
                        && o.get("scale").and_then(Value::as_i64).is_some_and(|n| (1..=10).contains(&n))
                        && is_int(&o["scale"])
                })
            }) {
                return unsupported(format!("scale against an immunity on {name}"));
            }
            if let Some(k) = e.keys().find(|k| !PROFILE_KEYS.contains(&k.as_str())) {
                return unsupported(format!("profile key {k} on {name}"));
            }
            // abilities.validate DRAIN_TEMP_HP.
            if !e.get("drain_temp_hp").map_or(true, |d| {
                d.as_object().is_some_and(|m| {
                    m.keys().all(|k| matches!(k.as_str(), "turns" | "group" | "over"))
                        && m.get("group").and_then(Value::as_str).is_some_and(|g| !g.trim().is_empty())
                        && m.get("turns").is_some_and(|v| is_int(v) && v.as_i64().is_some_and(|v| v >= 1))
                        && m.get("over").map_or(true, |v| is_int(v) && v.as_i64().is_some_and(|v| v >= 0))
                })
            }) {
                return unsupported(format!("temporary hit point drain on {name}"));
            }
            // abilities.validate DR_BYPASS profile fields.
            if !e.get("overcomes").map_or(true, |o| {
                o.as_array().is_some_and(|l| {
                    !l.is_empty() && l.iter().all(|p| p.as_str().is_some_and(|p| DR_PROPERTIES.contains(&p)))
                })
            }) || !e.get("enhancement").map_or(true, |v| is_int(v) && v.as_i64().is_some_and(|v| (0..=10).contains(&v)))
                || !e.get("armor_divisor").map_or(true, valid_divisor)
                || !e.get("cutting_wound").map_or(true, |v| {
                    v == &json!(true) && !e.contains_key("ray_cl") && !e.contains_key("damage_kind")
                })
                || !e.get("primitive_pen_only").map_or(true, |v| {
                    v == &json!(true) && e.get("primitive") == Some(&json!(true))
                        && e.get("pen").and_then(Value::as_i64).is_some_and(|pen| pen > 0)
                        && !e.contains_key("ray_cl") && !e.contains_key("damage_kind")
                })
            {
                return unsupported(format!("DR bypass fields on {name}"));
            }
            if let Some(p) = e.get("proven") {
                if !p.as_i64().is_some_and(|n| (1..=10).contains(&n))
                    || e.contains_key("check_bonus")
                    || e.get("best_pair").is_some_and(truthy)
                {
                    return unsupported(format!("proven dice on {name}"));
                }
            }
            // abilities.validate die_cap (40K Primitive (X)).
            if let Some(p) = e.get("die_cap") {
                if !p.as_i64().is_some_and(|n| (1..=10).contains(&n))
                    || e.contains_key("check_bonus")
                    || e.get("best_pair").is_some_and(truthy)
                {
                    return unsupported(format!("capped dice on {name}"));
                }
            }
            // abilities.validate EXTRA_HITS (40K bursts, Twin-linked, Storm).
            if let Some(h) = e.get("extra_hits") {
                let int = |k: &str| h.get(k).filter(|v| is_int(v)).and_then(Value::as_i64).filter(|n| (0..=20).contains(n));
                let ok = h.as_object().is_some_and(|o| o.len() == 4)
                    && h.get("twin").is_some_and(Value::is_boolean)
                    && h.get("storm").is_some_and(Value::is_boolean)
                    && match (int("per"), int("max")) {
                        (Some(per), Some(max)) => {
                            ((per > 0 && max > 0) || (per == 0 && max == 0))
                                && (per > 0 || h["twin"] == json!(true) || h["storm"] == json!(true))
                        }
                        _ => false,
                    }
                    && !e.contains_key("check_bonus")
                    && !e.get("best_pair").is_some_and(truthy)
                    && !["ray_cl", "damage_kind", "touch"].iter().any(|k| e.contains_key(*k));
                if !ok {
                    return unsupported(format!("extra hits on {name}"));
                }
            }
            if let Some(stun) = e.get("stun_test") {
                let ok = stun.as_object().is_some_and(|s| {
                    let expected = 2 + usize::from(s.contains_key("on_damage"));
                    s.len() == expected
                        && matches!(s.get("kind").and_then(Value::as_str), Some("shocking" | "concussive" | "psychic_scream_stun"))
                        && s.get("modifier").and_then(Value::as_i64).is_some_and(|n| (-200..=0).contains(&n))
                        && s.get("on_damage").is_none_or(Value::is_boolean)
                });
                if !ok {
                    return unsupported(format!("stun_test on {name}"));
                }
            }
            if let Some(snare) = e.get("snare") {
                if !snare.as_i64().is_some_and(|n| (0..=10000).contains(&n)) {
                    return unsupported(format!("snare on {name}"));
                }
            }
            // abilities POWER_FIELD: a melee flag.
            if e.get("power_field").is_some_and(|v| v != &json!(true)) || (e.get("power_field").is_some() && e.get("ranged").is_some_and(truthy)) {
                return unsupported(format!("power field on {name}"));
            }
            // abilities.validate_toxic (TOXIC).
            if let Some(t) = e.get("toxic") {
                let ok = t.as_object().is_some_and(|t| {
                    t.keys().all(|k| ["per_point", "scale", "value", "on_hit", "soak", "airborne"].contains(&k.as_str()))
                        && t.get("on_hit").is_none_or(|v| v == &json!(true))
                        && t.get("airborne").is_none_or(|v| v == &json!(true))
                        && t.get("soak").is_none_or(|v| v == &json!("tb"))
                        && t.get("per_point").and_then(Value::as_i64).is_some_and(|n| (-50..=0).contains(&n))
                        && t.get("scale").and_then(Value::as_i64).is_some_and(|n| (1..=10).contains(&n))
                        && t.get("value").and_then(Value::as_str).is_some_and(plain_dice)
                });
                if !ok {
                    return unsupported(format!("toxic on {name}"));
                }
            }
            // abilities.validate_extra_dice (EXTRA_DICE).
            if let Some(dice) = e.get("extra_dice") {
                let ok = dice.as_array().is_some_and(|l| {
                    !l.is_empty()
                        && l.iter().all(|x| {
                            x.as_object().is_some_and(|x| {
                                let per = x.contains_key("per_multiplier");
                                x.get("value").and_then(Value::as_str).is_some_and(|v| {
                                    plain_dice(v) && !(per && v.contains(['+', '-']))
                                }) && x.iter().all(|(k, v)| {
                                    k == "value"
                                        || (k == "within" && v.as_i64().is_some_and(|n| n >= 1) && v.is_i64())
                                        || (EXTRA_FLAGS.contains(&k.as_str()) && v == &json!(true))
                                })
                            })
                        })
                }) && !e.contains_key("ray_cl") && !e.contains_key("damage_kind") && !e.contains_key("check_bonus");
                if !ok {
                    return unsupported(format!("extra dice on {name}"));
                }
            }
            // abilities.validate_aligned_dice (ALIGNED_DICE).
            if let Some(dice) = e.get("aligned_dice") {
                let ok = dice.as_array().is_some_and(|l| {
                    !l.is_empty()
                        && l.iter().all(|x| {
                            x.as_object().is_some_and(|x| {
                                x.len() == 2
                                    && x.get("value").and_then(Value::as_str).is_some_and(plain_dice)
                                    && x.get("alignments").and_then(Value::as_array).is_some_and(|a| {
                                        let names: Vec<&str> = a.iter().filter_map(Value::as_str).collect();
                                        !a.is_empty()
                                            && names.len() == a.len()
                                            && names.iter().all(|n| ALIGNMENT_COMPONENTS.contains(n))
                                            && (1..names.len()).all(|k| !names[..k].contains(&names[k]))
                                    })
                            })
                        })
                }) && !e.contains_key("ray_cl") && !e.contains_key("damage_kind") && !e.contains_key("check_bonus");
                if !ok {
                    return unsupported(format!("aligned dice on {name}"));
                }
            }
            // abilities.validate_crit_riders: {kind, value[, per_multiplier]}.
            if !e.get("crit_riders").map_or(true, |c| {
                c.as_array().is_some_and(|c| {
                    c.iter().all(|r| {
                        r.as_object().is_some_and(|r| {
                            r.keys().all(|k| matches!(k.as_str(), "kind" | "value" | "per_multiplier"))
                                && r.get("kind").and_then(Value::as_str).is_some_and(|k| !k.is_empty())
                                && r.get("value").is_some_and(|v| v.is_string() || is_int(v))
                                && r.get("per_multiplier").map_or(true, |p| {
                                    p == &json!(true) && r.get("value").is_some_and(Value::is_string)
                                })
                        })
                    })
                })
            }) {
                return unsupported(format!("critical riders on {name}"));
            }
            // abilities.validate: denied_or_flanked is the only gate.
            if !e.get("precision_when").map_or(true, |w| w == &json!(PRECISION_WHEN)) {
                return unsupported(format!("precision_when on {name}"));
            }
            // abilities.validate: a paid slot names a pool of an iterative
            // routine; deflectable is a bool on a ranged profile, never a ray;
            // on_hit and contact are lists of effects.
            if !e.get("paid_slot").map_or(true, |p| {
                p.as_str().is_some_and(|p| pools.contains_key(p)) && e.get("offsets") == Some(&json!("iterative"))
            }) {
                return unsupported(format!("paid slot on {name}"));
            }
            if !e.get("deflectable").map_or(true, |d| {
                d.is_boolean() && e.get("ranged").is_some_and(truthy) && !(d == &json!(true) && e.contains_key("ray_cl"))
            }) {
                return unsupported(format!("deflectable on {name}"));
            }
            for k in ["on_hit", "contact"] {
                match e.get(k) {
                    None => {}
                    Some(Value::Array(subs)) => queue.extend(subs.iter().map(|s| (s, depth + 1))),
                    Some(_) => return unsupported(format!("{k} on {name}")),
                }
            }
            // abilities.validate_type_filters: a profile's by_type branches
            // are profiles, checked like the list's own.
            match e.get("by_type") {
                None => {}
                Some(Value::Array(branches)) => {
                    for b in branches {
                        match b.get("effect") {
                            Some(alt) if alt.get("op") == Some(&json!("profile")) => queue.push((alt, depth + 1)),
                            _ => return unsupported(format!("by_type on {name}")),
                        }
                    }
                }
                Some(_) => return unsupported(format!("by_type on {name}")),
            }
            if !e
                .get("nonlethal_packets")
                .map_or(true, |p| *p == json!(["base"]) || *p == json!(["base", "fury"]))
            {
                return unsupported(format!("nonlethal packets on {name}"));
            }
            let dice = e.get("dice").and_then(Value::as_str).and_then(parse_dice);
            if !dice.is_some_and(|(_, sides, _)| sides >= 1) {
                return unsupported(format!("dice expression on {name}"));
            }
            let int_or_absent = |k: &str| e.get(k).map_or(true, Value::is_i64);
            if !e.get("accuracy").is_some_and(Value::is_i64)
                || !int_or_absent("bonus")
                || !int_or_absent("critical")
                || !e.get("multiplier").map_or(true, |m| m.as_i64().is_some_and(|m| m >= 1))
            {
                return unsupported(format!("profile numbers on {name}"));
            }
            if !e.get("sb_damage").map_or(true, Value::is_boolean) {
                return unsupported(format!("sb_damage on {name}"));
            }
            if !e.get("damage_type").map_or(true, |v| v.as_str().is_some_and(|t| CRITICAL_TYPES.contains(&t))) {
                return unsupported(format!("damage_type on {name}"));
            }
            // abilities.validate_effect: ability_terms names the attack and
            // damage abilities, with whole damage halves.
            if let Some(t) = e.get("ability_terms") {
                let ability = |k: &str| t.get(k).map_or(true, |a| a.is_null() || a.as_str().is_some_and(|a| ABILITIES.contains(&a)));
                let ok = t.as_object().is_some_and(|o| o.keys().all(|k| ["attack", "damage", "halves"].contains(&k.as_str())))
                    && ability("attack")
                    && ability("damage")
                    && (t.get("damage").map_or(true, Value::is_null)
                        || t.get("halves").and_then(Value::as_i64).is_some_and(|h| (-20..=20).contains(&h)));
                if !ok {
                    return unsupported(format!("ability terms on {name}"));
                }
            }
            }
        Ok(())
    }

    /// The actor's attack of opportunity (roster.Turn.opportunity_rule): one
    /// named ordinary melee profile, and a declared flat-footed opening.
    fn check_threat(actor: &Value, rules: &Value) -> R<()> {
        let names: Vec<&Value> = match actor.get("opportunity") {
            None => Vec::new(),
            Some(n @ Value::String(_)) => vec![n],
            // roster.opportunity_rule: by form, "*" for any other.
            Some(Value::Object(by_form)) => by_form.values().collect(),
            Some(_) => return unsupported("opportunity rule"),
        };
        for name in names {
            let Some(rule) = name.as_str().and_then(|n| rules.get(n)) else {
                return unsupported("opportunity rule");
            };
            let e = &rule["effects"][0];
            if e["op"] != json!("profile")
                || e.get("ranged") == Some(&json!(true))
                || e.get("max_range").is_some()
                || e.get("ray_cl").is_some()
                || rule.get("provokes").is_some_and(|p| p != "attack (unarmed)")
            {
                return unsupported("opportunity rule");
            }
        }
        if actor.get("flat_footed").is_some_and(|f| f != &json!(true)) {
            return unsupported("flat-footed flag");
        }
        Ok(())
    }

    fn check_unit(unit: &Value) -> R<()> {
        let u = match unit.as_object() {
            Some(u) => u,
            None => return unsupported("unit record"),
        };
        if let Some(k) = u.keys().find(|k| !UNIT_KEYS.contains(&k.as_str())) {
            return unsupported(format!("unit key {k}"));
        }
        if !u.get("form").is_some_and(|f| f.is_null() || f.is_string()) {
            return unsupported("form name");
        }
        if u.get("permanent_hp_loss").is_some_and(|v| v.as_i64().is_none_or(|n| n < 0)) {
            return unsupported("invalid permanent HP loss");
        }
        if !u.get("gurps_regeneration_hours").map_or(true, |hours| hours.as_u64().is_some_and(|n| n > 0)) {
            return unsupported("GURPS regeneration progress");
        }
        if let Some(boon) = u.get("weapon_boon") {
            if boon.as_object().is_none_or(|record| {
                let extras = usize::from(record.contains_key("hit_effect")) + usize::from(record.contains_key("mind_affecting"));
                record.len() != 7 + extras || !valid_boon_damage(record)
            })
                || !boon["until"].as_i64().is_some_and(|n| n >= 0)
                || ["item", "rule"].iter().any(|key| boon[*key].as_str().is_none_or(py_blank)) {
                return unsupported("weapon boon record");
            }
        }
        let mods = match u.get("mods").and_then(Value::as_array) {
            Some(m) => m,
            None => return unsupported("modifier record"),
        };
        for m in mods {
            // abilities.Turn's modifier record, with an optional bonus type.
            let ok = m.as_object().is_some_and(|m| {
                m.len() == 5 + usize::from(m.contains_key("bonus")) + usize::from(m.contains_key("dr_bypass"))
                    && m.get("bonus").map_or(true, Value::is_string)
                    && m.get("dr_bypass").map_or(true, |l| l.as_str().and_then(dr_label).is_some())
                    && ["stat", "group", "until"].iter().all(|k| m.get(*k).is_some_and(Value::is_string))
                    && ["value", "expiry"].iter().all(|k| m.get(*k).is_some_and(Value::is_i64))
            });
            if !ok {
                return unsupported("modifier record");
            }
        }
        for m in mods {
            // Groups are read by name: ordinary invisibility (ended by an
            // attack, kept by preserve_concealment), outlining (faerie fire),
            // the stunned defender, haste and the pearl.
            mod_stat(m["stat"].as_str().unwrap_or(""))?;
        }
        // A grapple hold: the holder keeps its target, escape DC and pulse.
        if let Some(h) = u.get("holding") {
            let ok = h.as_object().is_some_and(|h| {
                h.len() == 3
                    && h.get("target").is_some_and(Value::is_u64)
                    && h.get("escape").is_some_and(Value::is_i64)
                    && h.get("pulse").is_some_and(Value::is_object)
            });
            if !ok {
                return unsupported("grapple hold");
            }
        }
        // abilities.Turn.fire: a multi-second casting in progress.
        if let Some(c) = u.get("casting") {
            let ok = c.as_object().is_some_and(|c| {
                c.keys().all(|k| matches!(k.as_str(), "rule" | "left" | "hp" | "turn" | "distracted"))
                    && c.get("rule").is_some_and(Value::is_string)
                    && c.get("left").is_some_and(|n| is_int(n) && n.as_i64().is_some_and(|n| n >= 1))
                    && ["hp", "turn"].iter().all(|k| c.get(*k).is_some_and(is_int))
                    && c.get("distracted").map_or(true, |d| d == &json!(true))
            });
            if !ok {
                return unsupported("casting record");
            }
        }
        // Damage over time (abilities.Turn.afflict): source, group, value,
        // kind, rounds left (null until an ending save) and the ending save.
        if let Some(dots) = u.get("dots") {
            let ok = dots.as_array().is_some_and(|l| !l.is_empty() && l.iter().all(dot_record));
            if !ok {
                return unsupported("damage over time record");
            }
        }
        // Pending retests (abilities RETEST).
        if let Some(retests) = u.get("retests") {
            let ok = retests.as_array().is_some_and(|l| !l.is_empty() && l.iter().all(retest_record));
            if !ok {
                return unsupported("retest record");
            }
        }
        // The entangled condition or a grapple by an effect (abilities.Turn.entangle).
        if u.get("snare").is_some_and(|v| !v.as_i64().is_some_and(|n| (0..=10000).contains(&n))) {
            return unsupported("Snare state");
        }
        if !u.get("entangled").map_or(true, entangled_record) {
            return unsupported("entanglement record");
        }
        // Stunning Fist targets found immune: [target index, declaration name]
        // pairs, appended by the strike and read by the adaptive withhold.
        let pair = |p: &Value| p.as_array().is_some_and(|p| p.len() == 2 && p[0].is_u64() && p[1].is_string());
        if !u.get("observed_immunity").map_or(true, |l| l.as_array().is_some_and(|l| l.iter().all(pair))) {
            return unsupported("observed immunity");
        }
        // Inspected resistances by target index, as inspect_resistance
        // writes them.
        let knowledge = |(k, v): (&String, &Value)| {
            k.parse::<usize>().is_ok_and(|n| n.to_string() == *k)
                && v.as_object().is_some_and(|o| {
                    o.len() == 5
                        && o.get("resistance").is_some_and(Value::is_object)
                        && o.get("immunities").is_some_and(Value::is_array)
                        && o.get("sr").is_some_and(is_int)
                        && o.get("critical").is_some_and(Value::is_boolean)
                        && o.get("sovereignty").is_some_and(Value::is_boolean)
                })
        };
        if !u.get("assessed").map_or(true, |a| a.as_object().is_some_and(|a| a.iter().all(knowledge))) {
            return unsupported("assessed resistances");
        }
        if !u.get("prone").map_or(true, Value::is_boolean) {
            return unsupported("prone flag");
        }
        if !u.get("held_by").map_or(true, Value::is_u64)
            || !u.get("hold_until").map_or(true, Value::is_i64)
        {
            return unsupported("grapple hold");
        }
        // Statuses are names (an opening's result, or one an encounter
        // handoff carries in). Only "disarmed" changes play beyond the
        // needs_status, blocked_status and opening checks, as in the reference.
        if !u.get("statuses").and_then(Value::as_array).is_some_and(|l| l.iter().all(Value::is_string)) {
            return unsupported("statuses");
        }
        if !u.get("spent").is_some_and(|s| s.as_array().is_some_and(|s| s.iter().all(Value::is_string))) {
            return unsupported("spent abilities");
        }
        if !u.get("cool").is_some_and(|c| c.as_object().is_some_and(|c| c.values().all(Value::is_i64))) {
            return unsupported("cooldowns");
        }
        if !u.get("recharging").map_or(true, |s| s.as_array().is_some_and(|s| s.iter().all(Value::is_string))) {
            return unsupported("recharging abilities");
        }
        if !u.get("left").is_some_and(|l| l.as_object().is_some_and(|l| l.values().all(is_int))) {
            return unsupported("pool balances");
        }
        if u.get("flat_footed").is_some_and(|f| f != &json!(true)) {
            return unsupported("flat-footed flag");
        }
        let amounts = |a: &Value| a.as_u64().is_some() || a.as_array().is_some_and(|l| l.iter().all(|n| n.as_u64().is_some()));
        if !u.get("power_attack").map_or(true, amounts) {
            return unsupported("Power Attack amount");
        }
        if !u.get("expertise").map_or(true, |x| x.as_u64().is_some()) {
            return unsupported("Combat Expertise amount");
        }
        if u.get("cleave_used").is_some_and(|c| c != &json!(true)) {
            return unsupported("cleave flag");
        }
        if u.get("deathblow_used").is_some_and(|c| c != &json!(true)) {
            return unsupported("deathblow flag");
        }
        if u.get("miss_reroll_used").is_some_and(|c| c != &json!(true)) {
            return unsupported("miss reroll flag");
        }
        if !u.get("hurt_kinds").map_or(true, |k| k.as_array().is_some_and(|k| k.iter().all(Value::is_string))) {
            return unsupported("hurt kinds record");
        }
        if !u.get("incoming").map_or(true, |x| x.as_u64().is_some())
            || !["pressure", "saw_idle"].iter().all(|k| u.get(*k).map_or(true, Value::is_boolean))
        {
            return unsupported("adaptive turn record");
        }
        if !u.get("opportunity_source").map_or(true, |s| s.is_null() || s.is_string()) {
            return unsupported("opportunity source");
        }
        if !u.get("observed").map_or(true, |o| o.as_array().is_some_and(|o| o.iter().all(Value::is_string))) {
            return unsupported("observed openings");
        }
        if !u.get("dodge_target").map_or(true, |t| t.as_u64().is_some()) {
            return unsupported("dodge target");
        }
        if !u.get("dodge_override").map_or(true, dodge_override) {
            return unsupported("dodge override");
        }
        if !u.get("fatigue").is_some_and(|f| f.as_u64().is_some()) {
            return unsupported("fatigue");
        }
        if let Some(d) = u.get("dreams") {
            let record = |v: &Value| {
                v.as_object().is_some_and(|r| {
                    r.iter().all(|(k, x)| match k.as_str() {
                        "active" | "engaged" | "learned" | "precision" => x.is_boolean(),
                        "used" | "round" => x.is_i64(),
                        _ => false,
                    })
                })
            };
            if !d.as_object().is_some_and(|d| d.values().all(record)) {
                return unsupported("dream state");
            }
        }
        for k in ["turns", "parries", "reactions", "opportunity_max", "opportunity_left"] {
            if !u.get(k).is_some_and(Value::is_i64) {
                return unsupported(format!("unit {k}"));
            }
        }
        for k in ["committed", "swift_debt", "conceded"] {
            if !u.get(k).is_some_and(Value::is_boolean) {
                return unsupported(format!("unit {k}"));
            }
        }
        let native = match u.get("native").and_then(Value::as_object) {
            Some(n) => n,
            None => return unsupported("native record"),
        };
        if native.len() != NATIVE_KEYS.len() || NATIVE_KEYS.iter().any(|k| !native.contains_key(*k)) {
            return unsupported("native record fields");
        }
        let f = |k: &str| native[k].clone();
        if !f("nonlethal").is_u64() {
            return unsupported("nonlethal damage");
        }
        // fused_round.Defender flags. Every read site mirrors these (the
        // strike's composite critical immunity and All-Out gate, the location
        // rerolls, the declared-stun immunity). is_mob and leader_down only
        // feed fused_round.check_morale, which the roster turn never calls:
        // they are carried unchanged. Python reads them by truthiness and the
        // kernel as booleans, so anything but a boolean stays refused.
        for k in ["all_out", "is_mob", "no_head", "no_neck", "no_brain", "critical_immune", "leader_down"] {
            if !f(k).is_boolean() {
                return unsupported(format!("defender {k}"));
            }
        }
        // A fused stance price (Defender.declare_stance) is already folded
        // into defense_value; begin_own_turn unwinds it.
        if !(f("stance").is_null() || f("stance").is_string()) || !f("stance_defense_delta").is_i64() {
            return unsupported("stance");
        }
        for k in ["ac", "dr", "defense_value", "hp", "multi_threat_count", "own_turns_completed"] {
            if !f(k).is_i64() {
                return unsupported(format!("defender {k}"));
            }
        }
        if !(f("max_hp").is_i64() || f("max_hp").is_null()) || !f("name").is_string() || !f("defense_skill").is_string() {
            return unsupported("defender name, skill or max HP");
        }
        if f("dr").as_i64().unwrap_or(0) < 0 {
            return unsupported("negative DR");
        }
        if !f("crippled").as_array().is_some_and(|c| c.iter().all(Value::is_string)) {
            return unsupported("crippled limbs");
        }
        let expiry = f("critical_expires_after_own_turn");
        if !(expiry.is_null() || expiry.is_u64()) || !f("incapacitated").is_boolean() || !f("own_turn_active").is_boolean() {
            return unsupported("critical turn state");
        }
        Ok(())
    }

    // ------------------------------------------------------------ state access

    fn nat(&self, k: usize, f: &str) -> &Value {
        let k = if f == "hp" || f == "nonlethal" { self.hp_owner[k] } else { k };
        &self.s["units"][k]["native"][f]
    }
    fn ni(&self, k: usize, f: &str) -> i64 {
        self.nat(k, f).as_i64().unwrap_or(0)
    }
    fn nb(&self, k: usize, f: &str) -> bool {
        self.nat(k, f).as_bool().unwrap_or(false)
    }
    fn set_nat(&mut self, k: usize, f: &str, v: Value) {
        if f == "hp" {
            let (old, new) = (self.ni(k, "hp"), v.as_i64().unwrap_or(0));
            let carried = std::mem::take(&mut self.carry[k]);
            if let Some(w) = self.watch[k].as_mut() {
                if old - new + carried > 0 {
                    w.push(old - new + carried);
                }
            }
        }
        // Body.track: hp and nonlethal live on the owner's body; the watch
        // stays with the body that was struck.
        let k = if f == "hp" || f == "nonlethal" { self.hp_owner[k] } else { k };
        self.s["units"][k]["native"][f] = v;
    }
    fn name(&self, k: usize) -> String {
        py_str(self.nat(k, "name"))
    }
    fn team(&self, k: usize) -> &str {
        self.s["actors"][k]["team"].as_str().unwrap_or("")
    }
    fn rule(&self, k: usize, name: &str) -> &Value {
        &self.sheets[k]["rules"][name]
    }
    fn policy(&self, k: usize) -> Vec<String> {
        self.sheets[k]["card"]["policy"]
            .as_array()
            .map(|p| p.iter().filter_map(|x| x.as_str().map(String::from)).collect())
            .unwrap_or_default()
    }
    /// Every rule name on the sheet (order-free uses only: the map is sorted).
    fn policy_all(&self, k: usize) -> Vec<String> {
        self.sheets[k]["rules"].as_object().map(|r| r.keys().cloned().collect()).unwrap_or_default()
    }
    fn pos(&self, k: usize) -> P {
        coords(&self.s["actors"][k]["position"]).unwrap_or([0.0; 3])
    }
    /// roster.Turn.travel: the form's mobility, flight modifiers, and haste's
    /// extra speed on the ground; an entangled creature moves at half speed
    /// (SRD Entangled; roster.Turn.prepare_action).
    fn travel(&self, k: usize, fly: bool) -> f64 {
        let speed = self.base_travel(k, fly);
        if self.s["units"][k].get("entangled").is_some() {
            speed / 2.0
        } else {
            speed
        }
    }
    fn base_travel(&self, k: usize, fly: bool) -> f64 {
        let x = &self.s["actors"][k];
        let form = self.s["units"][k]["form"].as_str().unwrap_or("");
        let mobility = x.get("mobility").and_then(|m| m.get(form)).cloned().unwrap_or(json!({}));
        let mods: Vec<Value> = self.s["units"][k]["mods"].as_array().cloned().unwrap_or_default();
        if fly {
            let base = mobility.get("fly").or(x.get("fly")).and_then(Value::as_f64).unwrap_or(0.0);
            let fly = mods
                .iter()
                .filter(|m| m["stat"] == json!("flight"))
                .filter_map(|m| m["value"].as_f64())
                .fold(base, f64::max);
            fly_speed(fly, &mods)
        } else {
            let speed = mobility.get("speed").or(x.get("speed")).and_then(Value::as_f64).unwrap_or(0.0);
            land_speed(speed, &mods, true).unwrap_or(speed)
        }
    }
    /// The actor's reach in feet (roster default 5).
    fn reach(&self, k: usize) -> f64 {
        self.s["actors"][k].get("reach").and_then(Value::as_f64).unwrap_or(5.0)
    }
    /// roster.Turn.target_engaged_in_melee: a creature on the attacker's side
    /// with an opportunity rule threatens the target.
    fn engaged(&self, i: usize, j: usize) -> bool {
        (0..self.n).any(|k| {
            k != j
                && self.present(k)
                && self.team(k) == self.team(i)
                && self.opportunity_rule(k).is_some_and(|r| !r.is_empty())
                && self.sees(k, j)
                && self.dist(k, j) <= self.reach(k)
        })
    }
    /// roster.Turn.opportunity_rule: one name, or one per form with "*" for
    /// any other.
    fn opportunity_rule(&self, k: usize) -> Option<String> {
        let spec = self.s["actors"][k].get("opportunity")?;
        let name = match spec {
            Value::Object(by_form) => {
                let form = self.s["units"][k]["form"].as_str().unwrap_or("");
                by_form.get(form).or_else(|| by_form.get("*"))?
            }
            other => other,
        };
        name.as_str().map(String::from)
    }
    fn dist(&self, a: usize, b: usize) -> f64 {
        dist(self.pos(a), self.pos(b))
    }
    /// roster.Turn.distance: from `k` to the creature it is bound to.
    fn distance(&self, k: usize) -> f64 {
        match self.other(k) {
            Some(j) if self.same_plane(k, j) => self.dist(k, j),
            _ => f64::INFINITY,
        }
    }
    /// roster.Turn.same_plane: an actor without a plane is on "material".
    fn plane(&self, k: usize) -> Value {
        self.s["actors"][k].get("plane").cloned().unwrap_or_else(|| json!("material"))
    }
    fn same_plane(&self, a: usize, b: usize) -> bool {
        self.plane(a) == self.plane(b)
    }
    fn standard(&self, k: usize) -> Vec<Value> {
        self.s["actors"][k].get("standard").and_then(Value::as_array).cloned().unwrap_or_default()
    }
    fn costs(&self, k: usize, name: &str) -> Vec<(String, i64)> {
        self.rule(k, name)
            .get("cost")
            .and_then(Value::as_object)
            .map(|c| c.iter().map(|(p, n)| (p.clone(), n.as_i64().unwrap_or(0))).collect())
            .unwrap_or_default()
    }
    /// The body whose balance of this pool a body spends (roster Pools).
    fn pool_of(&self, k: usize, pool: &str) -> usize {
        self.pool_owner[k].get(pool).and_then(Value::as_u64).map_or(k, |j| j as usize)
    }
    fn left(&self, k: usize, pool: &str) -> i64 {
        self.s["units"][self.pool_of(k, pool)]["left"][pool].as_i64().unwrap_or(0)
    }
    fn set_left(&mut self, k: usize, pool: &str, v: Value) {
        let k = self.pool_of(k, pool);
        self.s["units"][k]["left"][pool] = v;
    }
    /// The card's pools as round_upkeep and turn_upkeep read them.
    fn pools(&self, k: usize, regen: bool) -> (Vec<String>, Vec<Value>) {
        let mut names = Vec::new();
        let mut rows = Vec::new();
        for (name, pool) in self.sheets[k]["card"]["pools"].as_object().into_iter().flatten() {
            // roster.owns_pool: a shared pool is kept by its owner's upkeep.
            if self.pool_owner[k].contains_key(name) {
                continue;
            }
            let reset = pool.get("reset").cloned().unwrap_or(json!("manual"));
            let mut row = vec![json!(self.left(k, name)), pool["max"].clone(), reset];
            if regen {
                row.push(pool.get("regen").cloned().unwrap_or(json!(0)));
            }
            names.push(name.clone());
            rows.push(Value::Array(row));
        }
        (names, rows)
    }

    /// roster.Turn.alive: positive HP, not conceded, not escaped.
    fn alive(&self, k: usize) -> bool {
        self.ni(k, "hp") > 0
            && self.s["units"][k]["conceded"] != json!(true)
            && !self.s["escaped"].as_array().is_some_and(|e| e.contains(&json!(self.ids[k])))
            && self.summoned(k)
    }
    /// roster.Turn.summoned: an unsummoned, failed or expired creature is not
    /// in the encounter.
    fn summoned(&self, k: usize) -> bool {
        match self.s.get("summons").and_then(|m| m.get(&self.ids[k])) {
            None => true,
            Some(r) => {
                r["state"] == json!("active")
                    && r["from"].as_i64().is_some_and(|f| f <= self.round)
                    && r["until"].as_i64().is_some_and(|u| self.round < u)
            }
        }
    }
    /// roster.Turn.present: alive and arrived (arrival round, default 1).
    fn present(&self, k: usize) -> bool {
        self.alive(k) && self.s["actors"][k].get("arrival").and_then(Value::as_i64).unwrap_or(1) <= self.round
    }
    /// abilities.Turn.mod over abilities.mod_total: one stat's active
    /// modifiers, consolidated by bonus type.
    fn mod_sum(&self, k: usize, stat: &str) -> i64 {
        let mods = self.s["units"][k]["mods"].as_array().into_iter().flatten();
        let mut total = mod_total(mods.clone().filter(|m| m["stat"] == stat));
        if matches!(stat, "accuracy" | "check.str" | "check.dex") {
            total += self.sheets[k]["card"]["armor_nonproficiency"].as_i64().unwrap_or(0);
        }
        if matches!(stat, "accuracy" | "fort" | "ref" | "will" | "skill.*" | "check.*")
            && mods.clone().any(|m| m["stat"] == "frightened_source"
                && !m["group"].as_str().unwrap_or("").starts_with("40k.shock"))
        {
            total -= 2;
        }
        total
    }
    /// abilities.Turn.best_mod: equipment uses the highest active benefit.
    fn best_mod(&self, k: usize, stat: &str) -> i64 {
        self.s["units"][k]["mods"].as_array().into_iter().flatten()
            .filter(|m| m["stat"] == stat)
            .filter_map(|m| m["value"].as_i64())
            .max().unwrap_or(0)
    }
    /// abilities.Turn.sr (SR_MOD): k's spell resistance, the highest of its
    /// card's and its positive "sr" modifiers, less its negative ones, never
    /// below 0.
    fn sr(&self, k: usize) -> Value {
        let card = self.sheets[k]["card"].get("sr").cloned().unwrap_or(json!(0));
        let Some(mut best) = card.as_i64() else {
            return card;
        };
        let mut lowered = 0;
        for m in self.s["units"][k]["mods"].as_array().into_iter().flatten().filter(|m| m["stat"] == "sr") {
            let value = m["value"].as_i64().unwrap_or(0);
            if value > 0 {
                best = best.max(value);
            } else {
                lowered += value;
            }
        }
        json!(0.max(best + lowered))
    }
    /// abilities.Turn.temp_hp (TEMP_HP): j's highest pool.
    fn temp_hp(&self, j: usize) -> i64 {
        let pools = self.s["units"][j]["mods"].as_array().into_iter().flatten();
        pools.filter(|m| m["stat"] == "temp_hp").filter_map(|m| m["value"].as_i64()).max().unwrap_or(0).max(0)
    }
    /// abilities.Turn.absorb (TEMP_HP): lethal damage to j less what its
    /// temporary hit points take: up to its highest "temp_hp" pool, taken off
    /// every pool; a spent pool is removed and the points absorbed are an
    /// event. A casting under way, and a watched caster's next hit point
    /// change (roster.Turn.absorb), count them as damage dealt.
    fn absorb(&mut self, j: usize, amount: i64) -> i64 {
        let Some(mods) = self.s["units"][j]["mods"].as_array_mut() else {
            return amount;
        };
        let best = mods.iter().filter(|m| m["stat"] == "temp_hp").filter_map(|m| m["value"].as_i64()).max();
        let absorbed = best.map_or(0, |b| b.min(amount)).max(0);
        for m in mods.iter_mut().filter(|m| m["stat"] == "temp_hp") {
            let value = m["value"].as_i64().unwrap_or(0);
            m["value"] = json!(0.max(value - absorbed));
        }
        if absorbed != 0 {
            mods.retain(|m| m["stat"] != "temp_hp" || m["value"].as_i64().unwrap_or(0) > 0);
            self.soaked[j] += absorbed;
            self.event(json!({"actor": j, "temp_hp_absorbed": absorbed}));
            if let Some(hp) = self.s["units"][j].get("casting").and_then(|c| c["hp"].as_i64()) {
                self.s["units"][j]["casting"]["hp"] = json!(hp + absorbed);
            }
            if self.watch[j].is_some() {
                self.carry[j] = absorbed;
            }
        }
        amount - absorbed
    }
    /// abilities.Turn.resistance (ENERGY_RESIST_MOD): k's resistance to one
    /// damage kind, its card's entry raised to its highest "resist.<kind>"
    /// modifier; "immune" stays immune.
    fn resistance(&self, k: usize, kind: &str) -> Value {
        let card = self.sheets[k]["card"].get("resistance").and_then(|r| r.get(kind)).cloned().unwrap_or(json!(0));
        if card == json!("immune") || !RESIST_ENERGIES.contains(&kind) {
            return card;
        }
        let stat = format!("resist.{kind}");
        let best = self.s["units"][k]["mods"]
            .as_array()
            .into_iter()
            .flatten()
            .filter(|m| m["stat"] == stat.as_str())
            .filter_map(|m| m["value"].as_i64())
            .max();
        let flat = match (card.as_i64(), best) {
            (Some(c), Some(b)) => json!(c.max(b)),
            (None, Some(b)) => json!(b),
            _ => card,
        };
        if self.sheets[k]["card"]["half_damage"].as_array().is_some_and(|kinds| kinds.contains(&json!(kind))) {
            json!({"flat": flat, "half": true})
        } else {
            flat
        }
    }
    /// abilities.Turn.dr_parts: k's DR against a strike with DR properties
    /// props, less every entry they overcome (DR_BYPASS), and those entries.
    fn dr_parts(&self, k: usize, props: &[String]) -> R<(i64, Vec<Value>)> {
        let mut card = self.ni(k, "dr");
        let mut overcome = Vec::new();
        if let Some(label) = self.sheets[k]["card"].get("dr_bypass").and_then(Value::as_str) {
            if card != 0 && dr_overcome(label, props)? {
                overcome.push(json!({"dr": card, "bypass": label}));
                card = 0;
            }
        }
        let mut rows = Vec::new();
        for m in self.s["units"][k]["mods"].as_array().into_iter().flatten().filter(|m| m["stat"] == json!("dr")) {
            if let Some(label) = m.get("dr_bypass").and_then(Value::as_str) {
                if m["value"].as_i64().unwrap_or(0) != 0 && dr_overcome(label, props)? {
                    overcome.push(json!({"dr": m["value"], "bypass": label}));
                    continue;
                }
            }
            rows.push(m);
        }
        Ok((card + mod_total(rows.into_iter()), overcome))
    }
    /// abilities.Turn.dr: k's DR against a strike with no DR properties.
    fn dr(&self, k: usize) -> R<i64> {
        Ok(self.dr_parts(k, &[])?.0)
    }
    /// abilities.Turn.skill_mod: modifiers to one skill and to every skill.
    fn skill_mod(&self, k: usize, name: &str) -> i64 {
        self.mod_sum(k, &format!("skill.{name}")) + self.mod_sum(k, "skill.*")
    }
    /// abilities.Turn.check_mod: modifiers to one ability check and to every check.
    fn check_mod(&self, k: usize, ability: &str) -> i64 {
        self.mod_sum(k, &format!("check.{ability}")) + self.mod_sum(k, "check.*")
    }
    /// abilities.Turn.ability: the change in k's ability modifier.
    fn ability(&self, k: usize, a: &str) -> R<i64> {
        ability_delta(&self.sheets[k]["card"], &self.s["units"][k]["mods"], a)
    }
    /// abilities.Turn.ability_attack: the recorded attack ability, else
    /// Strength in melee and Dexterity at range.
    fn ability_attack(&self, i: usize, e: &Value) -> R<i64> {
        let k = match e.get("ability_terms") {
            Some(t) => t.get("attack").and_then(Value::as_str),
            None => Some(if e.get("ranged").is_some_and(truthy) { "dex" } else { "str" }),
        };
        match k {
            Some(k) => self.ability(i, k),
            None => Ok(0),
        }
    }
    /// abilities.Turn.ability_damage.
    fn ability_damage(&self, i: usize, e: &Value) -> R<i64> {
        let terms = e.get("ability_terms");
        let k = match terms {
            Some(t) => t.get("damage").and_then(Value::as_str),
            None => Some("str"),
        };
        let card = &self.sheets[i]["card"];
        let mods = &self.s["units"][i]["mods"];
        let Some(k) = k.filter(|k| !ability_rows(mods, k).is_empty()) else {
            return Ok(0);
        };
        let Some(terms) = terms else {
            return reject("missing damage ability");
        };
        let halves = terms["halves"].as_i64().unwrap_or(0);
        let (base, now) = score_modifiers(card, mods, k)?;
        Ok(ability_damage(now, halves) - ability_damage(base, halves))
    }
    /// abilities.Turn.characteristic_damage: the Strength Bonus delta a
    /// profile with sb_damage takes.
    fn characteristic_damage(&self, i: usize, e: &Value) -> R<i64> {
        let mods = &self.s["units"][i]["mods"];
        let modified = mods.as_array().into_iter().flatten().any(|m| m["stat"] == json!("char.s") || m["stat"] == json!("char.sb"));
        if !modified {
            return Ok(0);
        }
        let Some(adds) = e.get("sb_damage") else {
            return reject("missing damage characteristic");
        };
        // abilities DAMAGE_SCALE: the card's damage scale multiplies the change.
        let scale = self.sheets[i]["card"]["damage_scale"].as_i64().unwrap_or(1);
        if truthy(adds) { Ok(characteristic_bonus_delta(&self.sheets[i]["card"], mods, "s")? * scale) } else { Ok(0) }
    }
    /// abilities.Turn.sync_scores: sync_con_hp, then sync_tb_dr.
    fn sync_scores(&mut self, k: usize) -> R<()> {
        self.sync_con_hp(k)?;
        self.sync_tb_dr(k)?;
        self.constitution_zero(k);
        Ok(())
    }
    /// abilities.Turn.constitution_zero (ABILITY_ZERO): Constitution 0 kills.
    fn constitution_zero(&mut self, k: usize) {
        if self.ni(k, "hp") > 0 && zero_scores(&self.sheets[k]["card"], &self.s["units"][k]["mods"]).contains(&"con") {
            self.set_nat(k, "hp", json!(0));
            self.event(json!({"actor": k, "ability_zero": "con", "dead": true}));
        }
    }
    /// abilities.Turn.ability_loss (ABILITY_DAMAGE): j loses value points of
    /// one score, at most the score left, or heals them.
    fn ability_loss(&mut self, i: usize, j: usize, e: &Value, value: i64) -> R<()> {
        let ability = e.get("ability").and_then(Value::as_str).unwrap_or("").to_string();
        let drain = e.get("drain").is_some_and(truthy);
        if e["op"] == "ability_damage" {
            if !ABILITIES.contains(&ability.as_str()) {
                return unsupported("ability damage record");
            }
            check_ability_mod(&self.sheets[j]["card"], &ability)?;
            if value < 0 {
                return reject("negative ability damage");
            }
            let score = effective_score(&self.sheets[j]["card"], &self.s["units"][j]["mods"], &ability)?;
            let lost = value.min(score.max(0));
            let group = loss_group(&ability, drain);
            if lost != 0 {
                let at = self.s["units"][j]["mods"]
                    .as_array()
                    .and_then(|ms| ms.iter().position(|m| m["group"] == json!(group)));
                match at {
                    Some(x) => {
                        let v = self.s["units"][j]["mods"][x]["value"].as_i64().unwrap_or(0);
                        self.s["units"][j]["mods"][x]["value"] = json!(v - lost);
                    }
                    None => {
                        let expiry = self.op(
                            "mod_expiry",
                            json!({"turns": self.s["units"][j]["turns"], "duration": 1, "until": "encounter",
                                   "own_turn": j == self.i}),
                        )?;
                        let record = json!({"stat": ability, "value": -lost, "group": group, "until": "encounter",
                                            "expiry": expiry});
                        if let Some(ms) = self.s["units"][j]["mods"].as_array_mut() {
                            ms.push(record);
                        }
                    }
                }
            }
            let now = effective_score(&self.sheets[j]["card"], &self.s["units"][j]["mods"], &ability)?;
            let mut event = json!({"actor": i, "target": j, "effect": "ability_damage", "stat": ability,
                                   "value": lost, "score": now});
            if drain {
                event["drain"] = json!(true);
            }
            // Constitution moves hit points before the event, which shows them.
            let hp = self.ni(j, "hp");
            self.sync_con_hp(j)?;
            self.sync_tb_dr(j)?;
            if self.ni(j, "hp") != hp {
                event["hp"] = json!(self.ni(j, "hp"));
            }
            self.event(event);
            if lost != 0 && now <= 0 && ability != "con" {
                // ABILITY_ZERO: helpless (Constitution 0 is constitution_zero's).
                self.event(json!({"actor": j, "ability_zero": ability, "helpless": true}));
            }
            self.constitution_zero(j);
            return Ok(());
        }
        let all = ability == "all";
        if !all && !ABILITIES.contains(&ability.as_str()) {
            return unsupported("ability healing record");
        }
        let mut left = if e.get("value").is_some() { Some(value) } else { None };
        if left.is_some_and(|x| x < 0) {
            return reject("negative ability healing");
        }
        let names: Vec<&str> = if all { ABILITIES.to_vec() } else { vec![ability.as_str()] };
        let mut healed = 0;
        for k in names {
            let mut groups = vec![loss_group(k, false)];
            if drain {
                groups.push(loss_group(k, true));
            }
            for group in groups {
                let at = self.s["units"][j]["mods"]
                    .as_array()
                    .and_then(|ms| ms.iter().position(|m| m["group"] == json!(group)));
                let Some(x) = at else { continue };
                if left == Some(0) {
                    continue;
                }
                let v = self.s["units"][j]["mods"][x]["value"].as_i64().unwrap_or(0);
                let take = match left {
                    None => -v,
                    Some(l) => l.min(-v),
                };
                self.s["units"][j]["mods"][x]["value"] = json!(v + take);
                healed += take;
                if let Some(l) = left.as_mut() {
                    *l -= take;
                }
                if v + take == 0 {
                    if let Some(ms) = self.s["units"][j]["mods"].as_array_mut() {
                        ms.remove(x);
                    }
                }
            }
        }
        self.event(json!({"actor": i, "target": j, "effect": "ability_heal", "stat": ability, "value": healed}));
        self.sync_scores(j)
    }
    /// abilities.sync_tb_dr: a Toughness Bonus change moves DR.
    fn sync_tb_dr(&mut self, k: usize) -> R<()> {
        let want = characteristic_bonus_delta(&self.sheets[k]["card"], &self.s["units"][k]["mods"], "t")?;
        let have = self.s["units"][k].get("tb_dr").and_then(Value::as_i64).unwrap_or(0);
        let diff = want - have;
        if diff == 0 {
            return Ok(());
        }
        let dr = self.ni(k, "dr") + diff;
        if dr < 0 {
            return reject("damage reduction below 0");
        }
        self.set_nat(k, "dr", json!(dr));
        if let Some(u) = self.s["units"][k].as_object_mut() {
            if want != 0 {
                u.insert("tb_dr".into(), json!(want));
            } else {
                u.remove("tb_dr");
            }
        }
        Ok(())
    }
    /// abilities.sync_con_hp (D35E entity.js:2008-2014).
    fn sync_con_hp(&mut self, k: usize) -> R<()> {
        let have = self.s["units"][k].get("con_hp").and_then(Value::as_i64).unwrap_or(0);
        let want = con_hp(&self.sheets[k]["card"], &self.s["units"][k]["mods"], self.ni(k, "max_hp") - have)?;
        let diff = want - have;
        if diff == 0 {
            return Ok(());
        }
        let max = self.ni(k, "max_hp") + diff;
        self.set_nat(k, "max_hp", json!(max));
        let hp = (self.ni(k, "hp") + diff).min(max);
        self.set_nat(k, "hp", json!(hp));
        if let Some(u) = self.s["units"][k].as_object_mut() {
            if want != 0 {
                u.insert("con_hp".into(), json!(want));
            } else {
                u.remove("con_hp");
            }
        }
        Ok(())
    }
    /// abilities.Turn.form: the active form's record, or {}.
    fn form(&self, k: usize) -> FormRef {
        FormRef {
            sheets: Rc::clone(&self.sheets),
            k,
            name: self.s["units"][k]["form"].as_str().map(String::from),
        }
    }
    /// Defender.nonlethal_condition: None without nonlethal damage, else the
    /// kernel's staggered / unconscious verdict.
    fn condition(&mut self, k: usize) -> Option<String> {
        let nonlethal = self.nat(k, "nonlethal").as_u64().unwrap_or(0);
        if nonlethal == 0 {
            return None;
        }
        let hp = self.ni(k, "hp");
        self.op("nonlethal_condition", json!({"hp": hp, "nonlethal": nonlethal}))
            .ok()
            .and_then(|c| c.as_str().map(String::from))
    }
    fn unconscious(&mut self, k: usize) -> bool {
        self.condition(k).as_deref() == Some("unconscious")
    }
    /// abilities.Turn.disabled: helpless, or dazed (abilities.py DAZED: no
    /// actions, defenses kept).
    fn disabled(&mut self, k: usize) -> bool {
        self.evasion_blocked(k) || self.mod_sum(k, "dazed") > 0
    }
    fn evasion_blocked(&mut self, k: usize) -> bool {
        self.helpless(k) || self.mod_sum(k, "ffg_stunned") > 0
    }
    /// abilities.Turn.helpless: a Critical, an active skip, or unconscious;
    /// the suppression that also closes the evasion window.
    fn helpless(&mut self, k: usize) -> bool {
        self.s["units"][k].get("snare").is_some() || self.helpless_except_snare(k)
    }
    fn helpless_except_snare(&mut self, k: usize) -> bool {
        self.nb(k, "incapacitated")
            || self.mod_sum(k, "skip") > 0
            || self.unconscious(k)
            || !zero_scores(&self.sheets[k]["card"], &self.s["units"][k]["mods"]).is_empty()
    }
    /// abilities.Turn.expire: drop the acting unit's modifiers that end at
    /// this boundary of its turn.
    fn expire(&mut self, k: usize, at: &str) -> R<()> {
        let mods = self.s["units"][k]["mods"].as_array().cloned().unwrap_or_default();
        if mods.is_empty() {
            return Ok(());
        }
        // roster.Turn.expire: a lapsed flight lands.
        let flying = self.travel(k, true) > 0.0;
        let pairs: Vec<Value> = mods.iter().map(|m| json!([m["until"], m["expiry"]])).collect();
        let keep = self.op("expire", json!({"at": at, "turns": self.s["units"][k]["turns"], "mods": pairs}))?;
        let kept: Vec<Value> = mods
            .into_iter()
            .zip(keep.as_array().cloned().unwrap_or_default())
            .filter_map(|(m, kept)| {
                if kept.as_bool().unwrap_or(true) {
                    return Some(m);
                }
                // abilities.Turn.expire: sovereignty ends in exhaustion.
                if m["stat"] == "sovereignty" {
                    let f = self.s["units"][k]["fatigue"].as_i64().unwrap_or(0);
                    self.s["units"][k]["fatigue"] = json!(f + 3);
                }
                None
            })
            .collect();
        self.s["units"][k]["mods"] = Value::Array(kept);
        self.sync_scores(k)?;
        self.check_landing(k, flying)
    }
    /// roster.Turn.done. Records the winner once one side is left; an
    /// unconscious creature no longer holds its side.
    fn done(&mut self) -> bool {
        let mut teams: Vec<String> = Vec::new();
        for k in 0..self.n {
            let team = self.team(k).to_string();
            if self.alive(k) && !self.unconscious(k) && !teams.contains(&team) {
                teams.push(team);
            }
        }
        if teams.len() > 1 {
            return false;
        }
        self.s["winner"] = teams.first().map_or(json!("draw"), |t| json!(t));
        true
    }
    fn other(&self, k: usize) -> Option<usize> {
        match self.pair {
            Some((a, b)) if k == a => return Some(b),
            Some((a, b)) if k == b => return Some(a),
            _ => {}
        }
        if k == self.i {
            self.target
        } else {
            Some(self.i)
        }
    }
    /// roster.Turn.enemies: with wild_attack (40K Shock Table 131-140)
    /// every other present creature.
    fn enemies(&self, k: usize) -> Vec<usize> {
        let wild = self.mod_sum(k, "wild_attack") > 0;
        let order: Vec<usize> = self.s["order"]
            .as_array()
            .map(|o| o.iter().filter_map(|x| x.as_u64().map(|x| x as usize)).collect())
            .unwrap_or_default();
        order
            .into_iter()
            .filter(|&j| self.present(j) && (self.team(j) != self.team(k) || (wild && j != k)))
            .collect()
    }
    /// roster.Turn.sees: another plane is never seen, nor a creature off the
    /// observer's perceived list; a seeing sense sees past everything else;
    /// otherwise terrain.visible decides, with the creature invisible while
    /// it is flagged or modified invisible and not outlined.
    fn sees(&self, a: usize, b: usize) -> bool {
        self.sees_with_senses(a, b, true)
    }
    fn sees_with_senses(&self, a: usize, b: usize, include_senses: bool) -> bool {
        if a == b {
            return true;
        }
        if !self.same_plane(a, b) {
            return false;
        }
        let x = &self.s["actors"][a];
        let hidden = self.hidden(b);
        if let Some(perceived) = x.get("perceived").and_then(Value::as_array) {
            if !perceived.contains(&json!(self.ids[b])) {
                return false;
            }
        }
        if include_senses && self.sense_sees(a, b) {
            return true;
        }
        self.visible(a, b, hidden && !self.outlined(b))
    }
    fn declares_unaware(&self, observer: usize, attacker: usize) -> bool {
        let facts = &self.s["actors"][observer];
        let identity = json!(self.ids[attacker]);
        facts["perceived"].as_array().is_some_and(|list| !list.contains(&identity))
            && !facts["known"].as_array().is_some_and(|list| list.contains(&identity))
            && self.s["fixes"][self.ids[observer].as_str()].get(self.ids[attacker].as_str()).is_none()
            && !self.sense_locates(observer, attacker)
            && !self.sense_sees(observer, attacker)
    }
    /// The creature is flagged or modified invisible (roster.Turn.sees's
    /// `hidden`: the actor's invisible flag, or abilities.Turn.mod).
    fn hidden(&self, b: usize) -> bool {
        self.s["actors"][b].get("invisible").is_some_and(truthy) || self.mod_sum(b, "invisible") != 0
    }
    /// roster.Turn.optical_range: the declared heat contrast overrides usual
    /// living-creature defaults for a thermal lens.
    fn optical_range(&self, i: usize, j: usize) -> f64 {
        let visible_light = self.best_mod(i, "optical_darkvision");
        let emits_heat = self.s["actors"][j]["thermal_signature"].as_bool()
            .unwrap_or_else(|| living(&self.sheets[j]["card"]));
        if emits_heat {
            visible_light.max(self.best_mod(i, "optical_infravision")) as f64
        } else {
            visible_light as f64
        }
    }
    /// terrain.visible: solid and opaque zones block; true sight sees
    /// within its range; an invisible creature is otherwise unseen; fog
    /// blocks, and darkness beyond darkvision unless both ends are lit; the
    /// observer's sight range limits the rest.
    fn visible(&self, a: usize, b: usize, invisible: bool) -> bool {
        let x = &self.s["actors"][a];
        let (pa, pb) = (&x["position"], &self.s["actors"][b]["position"]);
        if !self.clear(pa, pb, &["solid", "opaque"]) {
            return false;
        }
        let distance = dist(self.pos(a), self.pos(b));
        if distance <= x.get("true_sight").and_then(Value::as_f64).unwrap_or(-1.0) {
            return true;
        }
        if invisible {
            return false;
        }
        let darkvision = x.get("darkvision").and_then(Value::as_f64).unwrap_or(-1.0);
        let lit = |p: &Value| self.tagged(p, "light");
        // terrain.OBSCURING blocks sight beyond terrain.OBSCURED_REACH.
        let mut blocked = vec!["fog"];
        if distance > OBSCURED_REACH {
            blocked.push(OBSCURING);
        }
        if distance > darkvision && !(lit(pa) && lit(pb)) {
            let optical_range = self.optical_range(a, b);
            blocked.push(if optical_range > 0.0 && distance <= optical_range {
                "magical_darkness"
            } else {
                "dark"
            });
        }
        let clear = self.clear(pa, pb, &blocked);
        distance <= x.get("sight").and_then(Value::as_f64).unwrap_or(f64::INFINITY) && clear
    }
    /// roster.Turn.within_sense: the sense reaches the creature on its plane.
    fn within_sense(&self, i: usize, j: usize, spec: &Value) -> bool {
        truthy(spec) && self.same_plane(i, j) && self.dist(i, j) <= spec["range"].as_f64().unwrap_or(-1.0)
    }
    /// roster.Turn.line_of_effect: no solid zone between the two.
    fn line_of_effect(&self, i: usize, j: usize) -> bool {
        self.clear(&self.s["actors"][i]["position"], &self.s["actors"][j]["position"], &["solid"])
    }
    /// An unpublished sense determines one of `what` and, when it says it
    /// needs line of effect, has it (roster.Turn.sense_locates, sense_sees
    /// and notice).
    fn custom_sense(&self, i: usize, j: usize, name: &str, spec: &Value, what: &[&str]) -> bool {
        !PUBLISHED_SENSES.contains(&name)
            && spec["determines"].as_str().is_some_and(|d| what.contains(&d))
            && (!spec.get("line_of_effect").is_some_and(truthy) || self.line_of_effect(i, j))
    }
    /// roster.Turn.recent: j's activity record from the last round, if any.
    fn recent(&self, j: usize) -> Option<Value> {
        let record = self.s.get("activity").and_then(|a| a.get(&self.ids[j]))?;
        let index = self.s["index"].as_i64().unwrap_or(0);
        (truthy(record) && record["index"].as_i64().is_some_and(|x| x > index - self.n as i64)).then(|| record.clone())
    }
    /// roster.Turn.sense_locates: blindsense with line of effect, tremorsense
    /// on the ground after physical activity, scent within 5 ft, or an
    /// unpublished sense that determines location or sight.
    fn sense_locates(&self, i: usize, j: usize) -> bool {
        if !self.present(j) {
            return false;
        }
        for (name, spec) in &self.senses[i] {
            if !self.within_sense(i, j, spec) {
                continue;
            }
            if name == "blindsense" && self.line_of_effect(i, j) {
                return true;
            }
            if name == "tremorsense" {
                let grounded = self.pos(i)[2] == 0.0 && self.pos(j)[2] == 0.0;
                if grounded && self.recent(j).is_some_and(|r| r.get("physical").is_some_and(truthy)) {
                    return true;
                }
            }
            if name == "scent" && self.dist(i, j) <= SCENT_PINPOINT {
                return true;
            }
            if self.custom_sense(i, j, name, spec, &["location", "sight"]) {
                return true;
            }
        }
        false
    }
    /// roster.Turn.sense_sees: blindsight in range (no line-of-effect test,
    /// as in Temple+), or an unpublished sense that determines sight.
    fn sense_sees(&self, i: usize, j: usize) -> bool {
        self.senses[i].iter().any(|(name, spec)| {
            self.within_sense(i, j, spec) && (name == "blindsight" || self.custom_sense(i, j, name, spec, &["sight"]))
        })
    }
    /// roster.Turn.aware: i knows j exists.
    fn aware(&mut self, i: usize, j: usize) {
        let id = json!(self.ids[j]);
        let actor = self.s["actors"][i].as_object_mut().expect("actor");
        let known = actor.entry("known").or_insert_with(|| json!([]));
        if let Some(k) = known.as_array_mut() {
            if !k.contains(&id) {
                k.push(id);
            }
        }
    }
    /// The state's per-observer record of what it knows about j (heard
    /// bearings, fixes), created as roster's setdefault chains create it.
    fn record_for(&mut self, key: &str, i: usize, j: usize, value: Value) {
        let (me, them) = (self.ids[i].clone(), self.ids[j].clone());
        let all = self.s.as_object_mut().expect("state").entry(key).or_insert_with(|| json!({}));
        let mine = all.as_object_mut().expect("checked record").entry(me).or_insert_with(|| json!({}));
        mine[them.as_str()] = value;
    }
    /// sensing.bearing: the unit vector from i to j, each part rounded to
    /// three places as Python's round does.
    fn bearing(&self, i: usize, j: usize) -> Value {
        let (a, b) = (self.pos(i), self.pos(j));
        let v = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
        let n = dist(a, b);
        let n = if n == 0.0 { 1.0 } else { n };
        json!(v.iter().map(|x| py_round3(x / n)).collect::<Vec<f64>>())
    }
    /// roster.Turn.notice: at the start of a turn, scent and unpublished
    /// presence or direction senses make an unseen enemy known; a direction
    /// sense (or a noted scent) records its bearing.
    fn notice(&mut self, i: usize, note_scent: bool) {
        for j in self.enemies(i) {
            if self.sees(i, j) {
                continue;
            }
            for (name, spec) in self.senses[i].clone() {
                let presence = name == "scent" || self.custom_sense(i, j, &name, &spec, &["presence", "direction"]);
                if !presence || !self.within_sense(i, j, &spec) {
                    continue;
                }
                let known = self.s["actors"][i].get("known").and_then(Value::as_array).is_some_and(|k| k.contains(&json!(self.ids[j])));
                if !known {
                    let source = spec.get("source").cloned().unwrap_or_else(|| json!(SRD_SENSING_SOURCE));
                    let id = self.ids[j].clone();
                    self.event(json!({"actor": i, "sensed": id, "sense": name, "located": false, "source": source}));
                }
                self.aware(i, j);
                let direction = if name == "scent" { note_scent } else { spec["determines"] == json!("direction") };
                if direction {
                    let bearing = self.bearing(i, j);
                    let index = self.s["index"].clone();
                    self.record_for("heard", i, j, json!({"index": index, "bearing": bearing, "sense": name}));
                    let id = self.ids[j].clone();
                    self.event(json!({"actor": i, "direction": id, "sense": name, "bearing": bearing}));
                }
            }
        }
    }
    /// roster.Turn.sheet_skill: the card's total for a skill, its name
    /// matched stripped and casefolded.
    fn sheet_skill(&self, i: usize, skill: &str) -> R<Option<i64>> {
        let skills = match self.sheets[i]["card"].get("skills") {
            None => return Ok(None),
            Some(Value::Object(m)) => m,
            Some(_) => return unsupported("card skills"),
        };
        let want = py_casefold(skill);
        let matches: Vec<&Value> = skills.iter().filter(|(k, _)| py_casefold(py_strip(k)) == want).map(|(_, v)| v).collect();
        if matches.len() > 1 {
            return reject(format!("ambiguous {skill} totals"));
        }
        match matches.first() {
            None => Ok(None),
            Some(v) => integer(v, -100000, 100000).map(Some),
        }
    }
    /// roster.Turn.listen: a free Listen check each round against every
    /// unseen, unlocated enemy on the observer's plane that made a sound
    /// since the observer's last turn (SRD Invisibility; sensing.listen_dc).
    fn listen(&mut self, i: usize) -> R<()> {
        for j in self.enemies(i) {
            if self.sees(i, j) || self.sense_locates(i, j) || !self.same_plane(i, j) {
                continue;
            }
            let Some(kind) = activity_kind(self.recent(j).as_ref()) else {
                continue;
            };
            let combat = kind == "combat";
            let id = self.ids[j].clone();
            let event = json!({"actor": i, "listen": id, "source": SRD_SENSING_SOURCE});
            let bonus = self.sheet_skill(i, "Listen")?;
            let ms_bonus = if combat { None } else { self.sheet_skill(j, "Move Silently")? };
            let (Some(bonus), true) = (bonus, combat || ms_bonus.is_some()) else {
                let missing = if bonus.is_none() { "Listen" } else { "Move Silently" };
                let mut e = event;
                e["result"] = json!("unresolved");
                e["missing"] = json!(missing);
                self.event(e);
                continue;
            };
            // (face, sheet bonus, skill.move_silently + skill.*)
            let move_silently = match ms_bonus {
                Some(b) if !combat => {
                    let face = self.die(20)?;
                    Some((face, b, self.skill_mod(j, "move_silently")))
                }
                _ => None,
            };
            let (pa, pb) = (self.s["actors"][i]["position"].clone(), self.s["actors"][j]["position"].clone());
            let mut obstacles: Vec<&str> = Vec::new();
            for z in self.zones() {
                if zone_span(&pa, &pb, z).is_none() {
                    continue;
                }
                for t in z["tags"].as_array().into_iter().flatten().filter_map(Value::as_str) {
                    if let Some((tag, _)) = LISTEN_OBSTACLES.iter().find(|(o, _)| *o == t) {
                        obstacles.push(tag);
                    }
                }
            }
            // sensing.listen_dc.
            let (row, base) = match kind {
                "combat" => ("in combat or speaking", 0),
                "half" => ("moving at half speed", move_silently.map_or(0, |(f, b, m)| f + b + m)),
                "full" => ("moving at full speed", move_silently.map_or(0, |(f, b, m)| f + b + m) - 4),
                _ => ("running or charging", move_silently.map_or(0, |(f, b, m)| f + b + m) - 20),
            };
            let distance_mod = py_floordiv(self.dist(i, j), LISTEN_DISTANCE_STEP) as i64;
            let obstacle_mod: i64 =
                obstacles.iter().map(|o| LISTEN_OBSTACLES.iter().find(|(t, _)| t == o).map_or(0, |(_, v)| *v)).sum();
            let dc = base + distance_mod + obstacle_mod;
            let face = self.die(20)?;
            let skill_mod = self.skill_mod(i, "listen");
            let total = face + bonus + skill_mod;
            let result = if total >= dc + PINPOINT_MARGIN {
                "pinpointed"
            } else if total >= dc {
                "detected"
            } else {
                "not heard"
            };
            let mut e = event;
            for (k, v) in [
                ("row", json!(row)),
                ("base_dc", json!(base)),
                ("distance_mod", json!(distance_mod)),
                ("obstacle_mod", json!(obstacle_mod)),
                ("dc", json!(dc)),
                ("move_silently", move_silently.map_or(Value::Null, |(f, b, m)| {
                    let mut ms = json!({"face": f, "bonus": b, "total": f + b + m});
                    if m != 0 {
                        ms["skill_mod"] = json!(m);
                    }
                    ms
                })),
                ("obstacles", json!(obstacles)),
                ("roll", json!(face)),
                ("bonus", json!(bonus)),
                ("listen_total", json!(total)),
                ("result", json!(result)),
            ] {
                e[k] = v;
            }
            if skill_mod != 0 {
                e["skill_mod"] = json!(skill_mod);
            }
            self.event(e);
            if result == "not heard" {
                continue;
            }
            self.aware(i, j);
            let bearing = self.bearing(i, j);
            let index = self.s["index"].clone();
            self.record_for("heard", i, j, json!({"index": index, "bearing": bearing, "sense": "hearing"}));
            if result == "pinpointed" {
                self.record_for("fixes", i, j, pb);
            }
        }
        Ok(())
    }
    /// roster.Turn.end_ordinary_invisibility: an attack or a hostile action
    /// ends ordinary (not greater) invisibility.
    fn end_ordinary_invisibility(&mut self, i: usize, reason: &str) {
        let mods = self.s["units"][i]["mods"].as_array().cloned().unwrap_or_default();
        let kept: Vec<Value> =
            mods.iter().filter(|m| !(m["stat"] == json!("invisible") && m["group"] == json!("invisibility"))).cloned().collect();
        if kept.len() != mods.len() {
            self.s["units"][i]["mods"] = Value::Array(kept);
            self.event(json!({"actor": i, "expired": "invisibility", "reason": reason}));
        }
    }
    /// roster.Turn.breaks_concealment: an attack, an effect on another
    /// creature (other than reading its resistances) or an area effect.
    fn breaks_concealment(&self, i: usize, name: &str) -> bool {
        self.rule(i, name)["effects"].as_array().is_some_and(|l| {
            l.iter().any(|e| {
                e["op"] == json!("profile")
                    || (e["target"] == json!("other") && e["op"] != json!("inspect_resistance"))
                    || e.get("radius").is_some_and(truthy)
            })
        })
    }
    /// roster.Turn.zones: the zones active this round (terrain.active).
    fn zones(&self) -> Vec<&Value> {
        let round = self.round;
        self.s.get("zones").and_then(Value::as_array).map_or(Vec::new(), |z| {
            z.iter()
                .filter(|z| {
                    z.get("start").and_then(Value::as_i64).unwrap_or(1) <= round
                        && z.get("end").and_then(Value::as_i64).map_or(true, |e| round <= e)
                })
                .collect()
        })
    }
    /// terrain.tags: every tag of the active zones that hold `p`.
    fn tags(&self, p: &Value) -> Vec<String> {
        let mut out: Vec<String> = Vec::new();
        for z in self.zones() {
            if zone_span(p, p, z).is_none() {
                continue;
            }
            for t in z["tags"].as_array().into_iter().flatten().filter_map(Value::as_str) {
                if !out.iter().any(|x| x == t) {
                    out.push(t.to_string());
                }
            }
        }
        out
    }
    fn tagged(&self, p: &Value, tag: &str) -> bool {
        self.tags(p).iter().any(|t| t == tag)
    }
    /// terrain.clear: no active zone with a blocking tag meets a→b.
    fn clear(&self, a: &Value, b: &Value, blocked: &[&str]) -> bool {
        !self.zones().into_iter().any(|z| zone_has(z, blocked) && zone_span(a, b, z).is_some())
    }
    /// roster.Turn.under_ceiling: 40K Hoverer flies no higher than the
    /// card's hover_ceiling.
    fn under_ceiling(&self, i: usize, points: &[Value]) -> R<()> {
        let Some(ceiling) = self.sheets[i]["card"]["hover_ceiling"].as_f64() else {
            return Ok(());
        };
        let above = points.iter().any(|p| {
            p.as_array().is_some_and(|p| p.len() == 3 && p[2].as_f64().is_some_and(|z| z > ceiling))
        });
        if above {
            return reject("a hoverer flies no higher than its ceiling");
        }
        Ok(())
    }
    /// terrain.cost: the feet a→b costs (rough ground adds its overlap,
    /// unless the mover ignores it: 40K Crawler).
    fn cost(&self, a: &Value, b: &Value, rough: bool) -> R<f64> {
        if !self.clear(a, b, &["solid", "barrier"]) {
            return reject("blocked segment");
        }
        let (pa, pb) = (coords(a).unwrap_or_default(), coords(b).unwrap_or_default());
        let length = dist(pa, pb);
        if pa[2] != 0.0 || pb[2] != 0.0 || !rough {
            return Ok(length);
        }
        let mut spans: Vec<(f64, f64)> =
            self.zones().into_iter().filter(|z| zone_has(z, &["rough"])).filter_map(|z| zone_span(a, b, z)).collect();
        spans.sort_by(|x, y| x.partial_cmp(y).unwrap_or(std::cmp::Ordering::Equal));
        let (mut end, mut extra) = (0.0f64, 0.0f64);
        for (l, h) in spans {
            extra += (h - l.max(end)).max(0.0);
            end = end.max(h);
        }
        Ok(length * (1.0 + extra))
    }
    /// roster.tumble_surface: the Tumble DC modifiers at the destination.
    fn tumble_surface(&self, origin: &Value, dest: &Value) -> R<Vec<(String, i64)>> {
        if !self.clear(origin, dest, &["deep_bog"]) {
            return reject("cannot Tumble in deep bog");
        }
        let tags = self.tags(dest);
        let has = |t: &str| tags.iter().any(|x| x == t);
        let mut out = Vec::new();
        for family in ["obstructed", "slippery"] {
            for (severity, value) in [("severely", 5), ("lightly", 2)] {
                let tag = format!("{severity}_{family}");
                if has(&tag) {
                    out.push((tag, value));
                    break;
                }
            }
        }
        if has("sloped") {
            out.push(("sloped".to_string(), 2));
        }
        Ok(out)
    }
    /// roster.Turn.outlined: a faerie-fire modifier outlines the creature.
    fn outlined(&self, j: usize) -> bool {
        self.s["units"][j]["mods"].as_array().is_some_and(|m| m.iter().any(|m| m["group"] == "faerie fire"))
    }
    /// roster.Turn.pinpointed: a locating sense, or a fix on the square the
    /// creature still occupies.
    fn pinpointed(&self, i: usize, j: usize) -> bool {
        if i != j && self.sense_locates(i, j) {
            return true;
        }
        self.s
            .get("fixes")
            .and_then(|f| f.get(&self.ids[i]))
            .and_then(|f| f.get(&self.ids[j]))
            .and_then(coords)
            .is_some_and(|f| f == self.pos(j))
    }
    /// roster.Turn.concealment: total when located but unseen; else the
    /// highest of an obscuring zone within 5 feet, j's concealment
    /// modifiers unless outlined (both ignored by an attacker that sees
    /// through them), and shadowy terrain unless outlined.
    fn concealment(&self, i: usize, j: usize) -> i64 {
        if !self.sees(i, j) && self.pinpointed(i, j) {
            return 50;
        }
        let mut chance = 0;
        if !self.sees_through(i, j) {
            if self.obscured(i, j) {
                chance = OBSCURED_CHANCE;
            }
            if !self.outlined(j) {
                chance = chance.max(self.mod_concealment(j));
            }
        }
        if self.outlined(j) {
            return chance;
        }
        let tags = self.tags(&self.s["actors"][j]["position"]);
        let optical_range = self.optical_range(i, j);
        let ignores_shadows = optical_range > 0.0 && self.dist(i, j) <= optical_range
            && !tags.iter().any(|tag| tag == "magical_darkness");
        chance.max(if !ignores_shadows && tags.iter().any(|tag| tag == "shadowy") { 20 } else { 0 })
    }
    /// abilities.mod_concealment: j's highest concealment modifier, else 0.
    fn mod_concealment(&self, j: usize) -> i64 {
        self.s["units"][j]["mods"]
            .as_array()
            .into_iter()
            .flatten()
            .filter(|m| m["stat"] == "concealment")
            .filter_map(|m| m["value"].as_i64())
            .max()
            .unwrap_or(0)
    }
    /// abilities.Turn.force_field_miss. The same percentile roll tests
    /// protection and overload. An overloaded field loses the whole group.
    fn force_field_miss(&mut self, i: usize, j: usize, ranged: bool) -> R<bool> {
        let mods = self.s["units"][j]["mods"].as_array().unwrap();
        let Some(field) = mods.iter().find(|m| m["stat"] == "force_field") else {
            return Ok(false);
        };
        let group = field["group"].clone();
        let min_range = mods.iter()
            .find(|m| m["stat"] == "field_ranged_only" && m["group"] == group)
            .and_then(|m| m["value"].as_i64());
        if let Some(min_ft) = min_range {
            if !ranged || dist(self.pos(i), self.pos(j)) < min_ft as f64 {
                return Ok(false);
            }
        }
        let protection = field["value"].as_i64().unwrap();
        let overload = mods.iter()
            .find(|m| m["stat"] == "field_overload" && m["group"] == group)
            .and_then(|m| m["value"].as_i64()).unwrap_or(0);
        let roll = self.die(100)?;
        let stopped = roll <= protection;
        let overloaded = roll <= overload;
        if overloaded {
            let unit = &mut self.s["units"][j];
            unit["mods"].as_array_mut().unwrap().retain(|m| m["group"] != group);
            if let Some(balance) = group.as_str().and_then(|g| unit["left"].get_mut(g)) {
                *balance = json!(0);
            }
        }
        self.event(json!({"actor": i, "target": j, "force_field": group, "protection": protection,
                          "overload": overload, "roll": roll, "stopped": stopped, "overloaded": overloaded}));
        Ok(stopped)
    }
    /// roster.Turn.sees_through: i's true sight reaches j, or a seeing
    /// sense finds it.
    fn sees_through(&self, i: usize, j: usize) -> bool {
        let true_sight = self.s["actors"][i].get("true_sight").and_then(Value::as_f64).unwrap_or(-1.0);
        dist(self.pos(i), self.pos(j)) <= true_sight || self.sense_sees(i, j)
    }
    /// roster.Turn.obscured: an obscuring zone meets the line from i to j,
    /// 5 feet or less long.
    fn obscured(&self, i: usize, j: usize) -> bool {
        i != j
            && dist(self.pos(i), self.pos(j)) <= OBSCURED_REACH
            && !self.clear(&self.s["actors"][i]["position"], &self.s["actors"][j]["position"], &[OBSCURING])
    }
    /// roster.Turn.fogbound: a movement speed from point `at`, 5 feet at
    /// most inside solid fog.
    fn fogbound(&self, at: &Value, speed: f64) -> f64 {
        if self.tagged(at, SOLID_FOG) { speed.min(SOLID_FOG_SPEED) } else { speed }
    }
    /// roster.Turn.struck: an unseen attacker's hit reveals it to the
    /// creature struck (its square when close, else only its presence).
    fn struck(&mut self, i: usize, j: usize, event: &Map<String, Value>, e: &Value) {
        if i == j || self.sees(j, i) || !self.present(j) {
            return;
        }
        if !event.get("hit_chassis").is_some_and(truthy) || event.get("defended").is_some_and(truthy) {
            return;
        }
        let (me, them) = (self.ids[i].clone(), self.ids[j].clone());
        if !e.get("ranged").is_some_and(truthy) && self.reach(i) <= 5.0 {
            let position = self.s["actors"][i]["position"].clone();
            let fixes = self.s.as_object_mut().expect("state").entry("fixes").or_insert_with(|| json!({}));
            let mine = fixes.as_object_mut().expect("fixes").entry(them).or_insert_with(|| json!({}));
            mine[me.as_str()] = position.clone();
            self.event(json!({"actor": j, "pinpointed": me, "position": position, "source": SENSING_SOURCE}));
        } else {
            let actor = self.s["actors"][j].as_object_mut().expect("actor");
            let known = actor.entry("known").or_insert_with(|| json!([]));
            if let Some(k) = known.as_array_mut() {
                if !k.contains(&json!(me)) {
                    k.push(json!(me));
                }
            }
            self.event(json!({"actor": j, "sensed": me, "located": false, "source": SENSING_SOURCE}));
        }
    }
    /// roster.Turn.bind: both sides keep a (empty) dream record of the other.
    fn bind(&mut self, a: usize, b: usize) {
        self.target = Some(b);
        for (x, y) in [(a, b), (b, a)] {
            let key = self.ids[y].clone();
            let unit = self.s["units"][x].as_object_mut().expect("validated unit");
            let dreams = unit.entry("dreams").or_insert_with(|| json!({}));
            if let Some(d) = dreams.as_object_mut() {
                d.entry(key).or_insert_with(|| json!({}));
            }
            self.partner[x] = Some(y);
            self.sync_dream(x);
        }
    }
    /// Mirror roster's `u["dream"]` alias into the unit while it is bound,
    /// so checkpoints see it as the reference does.
    fn sync_dream(&mut self, k: usize) {
        let alias = self.partner[k].map(|y| self.s["units"][k]["dreams"][self.ids[y].as_str()].clone());
        if let Some(u) = self.s["units"][k].as_object_mut() {
            match alias {
                Some(d) => {
                    u.insert("dream".into(), d);
                }
                None => {
                    u.remove("dream");
                }
            }
        }
    }
    /// Pop every `dream` alias (roster.Turn.run, at the start and the end).
    fn drop_dreams(&mut self) {
        self.partner = vec![None; self.n];
        for k in 0..self.n {
            self.sync_dream(k);
        }
    }
    /// Put back the aliases saved before a borrowed swing (opportunity, Cleave).
    fn restore_partners(&mut self, saved: Vec<Option<usize>>) {
        self.partner = saved;
        for k in 0..self.n {
            self.sync_dream(k);
        }
    }
    /// The unit's current dream (roster's `u["dream"]`), or {} unbound.
    fn dream(&self, k: usize) -> Value {
        self.partner[k]
            .map(|y| self.s["units"][k]["dreams"][self.ids[y].as_str()].clone())
            .unwrap_or_else(|| json!({}))
    }
    fn set_dream(&mut self, k: usize, key: &str, v: Value) {
        if let Some(y) = self.partner[k] {
            let id = self.ids[y].clone();
            self.s["units"][k]["dreams"][id.as_str()][key] = v;
            self.sync_dream(k);
        }
    }
    /// roster.Turn.dream_rounds: every body on i's hit-point track.
    fn dream_rounds(&self, i: usize, j: usize) -> i64 {
        let owner = self.hp_owner[i];
        (0..self.n)
            .filter(|&k| self.hp_owner[k] == owner)
            .map(|k| self.s["units"][k]["dreams"][self.ids[j].as_str()]["used"].as_i64().unwrap_or(0))
            .sum()
    }
    /// roster.Turn.learned_against: any creature's engaged, learned dream of j.
    fn learned_against(&self, j: usize) -> bool {
        (0..self.n).any(|k| {
            let d = &self.s["units"][k]["dreams"][self.ids[j].as_str()];
            d["engaged"] == json!(true) && d["learned"] == json!(true)
        })
    }

    // ------------------------------------------------------------ kernel

    /// A kernel transition, counted by name.
    fn op(&mut self, name: &str, mut args: Value) -> R<Value> {
        args["op"] = json!(name);
        let seen = self.ops.entry(name).or_insert(json!(0));
        *seen = json!(seen.as_u64().unwrap_or(0) + 1);
        transitions::apply(args).map_err(Stop::Rejected)
    }

    /// One die from the retained tape, with the reference error text, or
    /// from the reference's seeded generator when there is no tape.
    fn die(&mut self, n: i64) -> R<i64> {
        if let Some(rng) = self.rng.as_mut() {
            let Ok(sides) = u32::try_from(n) else {
                return unsupported(format!("d{n} without a retained tape"));
            };
            if sides == 0 {
                return unsupported("d0 without a retained tape");
            }
            let value = rng.die(sides) as i64;
            self.dice.push(json!([n, value]));
            return Ok(value);
        }
        let len = self.s["tape"].as_array().map_or(0, Vec::len);
        let cursor = self.s.get("cursor").cloned().unwrap_or(json!(0));
        let i = match cursor.as_u64() {
            Some(i) if is_int(&cursor) && (i as usize) <= len => i as usize,
            _ => return reject("invalid cursor"),
        };
        if i == len {
            return reject(format!("retained dice exhausted at {i}"));
        }
        let face = self.s["tape"][i].clone();
        let value = match face.as_array().map(Vec::as_slice) {
            Some([s, v]) if is_int(s) && is_int(v) && s.as_i64() == Some(n) => v.as_i64().filter(|v| (1..=n).contains(v)),
            _ => None,
        };
        let Some(value) = value else {
            return reject(format!(
                "retained die mismatch at {i} requested d{n}, found {}",
                py_repr(&face)
            ));
        };
        self.s["cursor"] = json!(i + 1);
        self.dice.push(json!([n, value]));
        Ok(value)
    }

    fn checkpoint(&mut self, kind: &str, payload: Value) {
        if !self.capture {
            return;
        }
        // Copy the state without the sheets, tape and bundles, rather than
        // cloning them only to drop them.
        let state: Map<String, Value> = self
            .s
            .as_object()
            .into_iter()
            .flatten()
            .filter(|(k, _)| !STATIC_KEYS.contains(&k.as_str()))
            .map(|(k, v)| (k.clone(), v.clone()))
            .collect();
        // event_trace: a checkpoint reads every body through its track and pools.
        let mut projected = Value::Object(state);
        self.project_shared(&mut projected);
        let state = projected;
        let cursor = self
            .s
            .get("cursor")
            .cloned()
            .unwrap_or_else(|| json!(self.dice.len()));
        self.checkpoints.push(json!({
            "kind": kind,
            "cursor": cursor,
            "dice": self.dice,
            "payload": payload,
            "state": state,
            "local": {"i": self.i},
        }));
    }

    fn event(&mut self, e: Value) {
        self.events.push(e.clone());
        self.checkpoint("event", e);
    }

    // ------------------------------------------------------------ the turn

    fn turn(&mut self, mut plan: Map<String, Value>) -> R<Value> {
        let i = self.i;
        // abilities WARP_INSTABILITY: hit points at the start of this step.
        let units = self.s["units"].as_array().map_or(0, Vec::len);
        let hp_start: Vec<i64> = (0..units).map(|k| self.ni(k, "hp")).collect();
        // abilities POWER THROUGH PAIN: the events and HP the next scan
        // looks past (the step's, from its start).
        let mut pain: (usize, Vec<i64>) = (0, hp_start.clone());
        self.moved = false;
        self.charge_attack = None;
        // roster.Turn.run: declaration checks, in the reference order.
        if plan.keys().any(|k| !DECLARATIONS.contains(&k.as_str())) {
            return reject("unknown declaration");
        }
        self.complete_summons(i);
        if !(self.present(i) || plan.is_empty()) {
            return reject("absent actor cannot declare actions");
        }
        if let Some(k) = plan.keys().find(|k| !SUPPORTED_DECLARATIONS.contains(&k.as_str())) {
            return unsupported(format!("declaration {k}"));
        }
        for w in ["main", "swift"] {
            if plan.get(w).is_some_and(|v| v.is_array() || v.is_object()) {
                return unsupported("non-scalar window choice");
            }
        }
        let snared = self.s["units"][i].get("snare").is_some();
        let mut snare_choice = None;
        if snared || plan.contains_key("escape_snare") {
            if !snared {
                return reject("no Snare to escape");
            }
            if plan.iter().any(|(k, v)| k != "escape_snare" && !(matches!(k.as_str(), "main" | "swift") && v == &json!("pass"))) {
                return reject("Snare allows only an escape attempt");
            }
            let scores = &self.sheets[i]["card"]["characteristics"];
            if let Some(choice) = plan.get("escape_snare") {
                let Some(stat @ ("s" | "ag")) = choice.as_str().filter(|k| scores.get(*k).is_some()) else {
                    return reject("Snare escape needs declared Strength or Agility");
                };
                snare_choice = Some(if stat == "s" { "s" } else { "ag" });
            } else if plan.get("main") != Some(&json!("pass")) {
                snare_choice = ["ag", "s"].into_iter().filter(|k| scores.get(*k).is_some())
                    .max_by_key(|k| self.characteristic(i, k).unwrap_or(0));
            }
        }
        if plan.contains_key("charge") && !plan.contains_key("move") {
            return reject("charge requires a move");
        }
        let main = match plan.get("main") {
            None => self.s["units"][i]["casting"]["rule"].as_str(),
            Some(v) if v.as_str() == Some("auto") => self.s["units"][i]["casting"]["rule"].as_str(),
            Some(v) => v.as_str(),
        };
        if let Some(main) = main {
            if self.rule(i, main).get("full_round").is_some_and(truthy)
                && ["move", "stride", "toward", "path", "shadow", "exit", "retrieve"].iter().any(|k| plan.contains_key(*k))
            {
                return reject("full-round casting excludes movement");
            }
        }
        let truthy = |v: Option<&Value>| match v {
            None | Some(Value::Null) | Some(Value::Bool(false)) => false,
            Some(Value::Number(n)) => n.as_f64() != Some(0.0),
            Some(Value::String(x)) => !x.is_empty(),
            Some(Value::Array(x)) => !x.is_empty(),
            Some(Value::Object(x)) => !x.is_empty(),
            Some(_) => true,
        };
        let routed = plan.contains_key("move") || plan.contains_key("path");
        if !plan.get("accelerated_tumble").map_or(true, Value::is_boolean) {
            return reject("invalid acceleration flag");
        }
        if plan.get("accelerated_tumble") == Some(&json!(true)) && !(truthy(plan.get("tumble")) && routed) {
            return reject("acceleration requires a tumbling route");
        }
        if plan.contains_key("tumble_order") && !(truthy(plan.get("tumble")) && routed) {
            return reject("Tumble tie order requires a tumbling route");
        }
        if let Some(form) = plan.get("form") {
            if form.as_str().is_some_and(|f| self.drops(i).contains_key(f)) {
                return reject("retrieve dropped form first");
            }
        }
        if let Some(r) = plan.get("ready").cloned() {
            self.declare_ready(i, &r, &plan)?;
            plan.insert("main".into(), json!("auto"));
            if self.s.get("timeline").is_none() {
                let order: Vec<Value> = self.order().iter().map(|&k| json!(self.ids[k])).collect();
                let index = self.s["index"].as_u64().unwrap_or(0) as usize % self.n;
                self.s["timeline"] = json!({
                    "order": order, "pending": order[index..].to_vec(), "round": self.round,
                    "ready": {}, "opened": false,
                });
                self.s["held"] = json!({});
            }
        }
        if self.s.get("timeline").is_some() {
            let key = self.clock(json!({"op": "begin"}))?;
            let key = key.as_str().unwrap_or("").to_string();
            if self.s["held"].as_object_mut().and_then(|h| h.remove(&key)).is_some() {
                self.event(json!({"expired": key}));
            }
        }
        // roster.Turn.run: drop the dream aliases; an engaged dream ends.
        self.drop_dreams();
        if let Some(dreams) = self.s["units"][i].get_mut("dreams").and_then(Value::as_object_mut) {
            for d in dreams.values_mut() {
                if d["engaged"] == json!(true) {
                    let active = d["learned"] != json!(true) && d["used"].as_i64().unwrap_or(0) < 3;
                    d["active"] = json!(active);
                    d["engaged"] = json!(false);
                    d["precision"] = json!(false);
                }
            }
        }
        // roster.Turn.run: regeneration, from its starting round, up to the
        // body's own maximum.
        let regen = self.s["actors"][i].get("regeneration").and_then(Value::as_i64).unwrap_or(0);
        let start = self.s["actors"][i].get("regen_start").and_then(Value::as_i64).unwrap_or(1);
        // abilities REGENERATION_BYPASS: the kinds that hurt since the last turn.
        let stopped = self.s["units"][i].as_object_mut().and_then(|u| u.remove("hurt_kinds"));
        if regen != 0 && self.present(i) && self.round >= start {
            if let Some(kinds) = stopped.filter(|k| k.as_array().is_some_and(|k| !k.is_empty())) {
                let kinds: Vec<&str> = kinds.as_array().into_iter().flatten().filter_map(Value::as_str).collect();
                self.event(json!({"actor": i, "regeneration": 0, "stopped": kinds.join(", ")}));
            } else {
                let amount = regen.min(self.ni(i, "max_hp") - self.ni(i, "hp"));
                let hp = self.ni(i, "hp") + amount;
                self.set_nat(i, "hp", json!(hp));
                self.event(json!({"actor": i, "regeneration": amount}));
            }
        }
        // roster.Turn.run: note_scent, then notice and listen.
        let note_scent = plan.remove("note_scent").unwrap_or(json!(false));
        if truthy(Some(&note_scent)) {
            let scent = self.sheets[i]["card"].get("senses").is_some_and(|x| x.get("scent").is_some())
                || self.s["actors"][i].get("senses").is_some_and(|x| x.get("scent").is_some());
            if note_scent != json!(true) || !scent {
                return reject("no scent to note");
            }
            if ["move", "path", "toward", "stride", "shadow", "retrieve"].iter().any(|k| plan.contains_key(*k)) {
                return reject("noting a scent's direction is a move action");
            }
        }
        if self.present(i) && self.sensing {
            self.notice(i, truthy(Some(&note_scent)));
            if crate::turn::truthy(self.s.get("hearing").unwrap_or(&Value::Null)) {
                self.listen(i)?;
            }
        }
        // abilities.Turn.run
        if self.done() {
            return reject("encounter already over");
        }
        if let Some(group) = plan.get("purge_group") {
            // A single-purge main action may name the condition it removes.
            let name = plan.get("main").and_then(Value::as_str);
            let rule = name.map_or(&Value::Null, |n| self.rule(i, n));
            let purges: Vec<&Value> = rule["effects"].as_array().map_or(vec![], |l| l.iter().filter(|e| e["op"] == json!("purge")).collect());
            let ok = rule.get("time") == Some(&json!("main"))
                && purges.len() == 1
                && group.is_string()
                && purges[0]["groups"].as_array().is_some_and(|gs| gs.contains(group));
            if !ok {
                return reject("purge choice requires an explicit main action and supported condition");
            }
            self.purge_selection = Some((i, name.unwrap_or("").to_string(), group.as_str().unwrap_or("").to_string()));
        }
        // Round upkeep at the first turn of a round.
        let round_start = match self.s.get("timeline") {
            Some(tl) => tl["pending"] == tl["order"],
            None => self.s["index"].as_u64().unwrap_or(0) % self.n as u64 == 0,
        };
        if round_start {
            for j in 0..self.n {
                if let Some(u) = self.s["units"][j].as_object_mut() {
                    u.remove("cleave_used");
                }
                if !self.present(j) {
                    continue;
                }
                let up = self.op(
                    "round_upkeep",
                    json!({
                        "reactions": self.sheets[j]["card"].get("reactions").cloned().unwrap_or(json!(1)),
                        "opportunity_max": self.s["units"][j]["opportunity_max"],
                        "hp": self.ni(j, "hp"),
                        "max_hp": self.ni(j, "max_hp"),
                        "recovery": self.form(j).get("recovery").cloned().unwrap_or(json!(0)),
                        "pools": self.pools(j, false).1,
                    }),
                )?;
                let restored = up["restored"].as_i64().unwrap_or(0);
                if restored != 0 {
                    let hp = self.ni(j, "hp");
                    self.set_nat(j, "hp", json!(hp + restored));
                    self.event(json!({"actor": j, "recovery": restored}));
                }
                self.s["units"][j]["reactions"] = up["reactions"].clone();
                self.s["units"][j]["opportunity_left"] = up["opportunity_left"].clone();
                for (name, n) in self.pools(j, false).0.into_iter().zip(up["pools"].as_array().cloned().unwrap_or_default()) {
                    self.set_left(j, &name, n);
                }
            }
        }
        if !self.present(i) {
            // abilities.Turn.entangle_tick: the absent source's durations still run.
            self.entangle_tick(i, true)?;
            let index = self.s["index"].as_u64().unwrap_or(0);
            self.s["index"] = json!(index + 1);
            return self.close_turn(i, json!({"actor": i, "absent": true}), false);
        }
        // An adaptive actor reads the pressure of the previous round.
        if self.adaptive[i] {
            let turns = self.s["units"][i]["turns"].as_i64().unwrap_or(0);
            let Some(u) = self.s["units"][i].as_object_mut() else { return unsupported("unit record") };
            let incoming = u.remove("incoming").and_then(|x| x.as_i64()).unwrap_or(0);
            u.insert("pressure".into(), json!(incoming >= 3));
            u.insert("saw_idle".into(), json!(turns > 0 && incoming == 0));
        }
        // A declared flat-footed opening ends when the creature first acts.
        if let Some(u) = self.s["units"][i].as_object_mut() {
            u.remove("flat_footed");
            u.remove("expertise");
            u.remove("power_attack");
            u.remove("miss_reroll_used");
        }
        // Turn upkeep, start-of-turn expiry (no modifiers), then the own turn.
        let (names, pools) = self.pools(i, true);
        let up = self.op(
            "turn_upkeep",
            json!({"turns": self.s["units"][i]["turns"], "swift_debt": self.s["units"][i]["swift_debt"], "pools": pools}),
        )?;
        self.s["units"][i]["turns"] = up["turns"].clone();
        self.s["units"][i]["parries"] = json!(0);
        self.s["units"][i]["committed"] = json!(false);
        self.expire(i, "start")?;
        self.swift = up["swift"].as_bool().unwrap_or(false);
        self.s["units"][i]["swift_debt"] = up["swift_debt"].clone();
        for (name, n) in names.into_iter().zip(up["pools"].as_array().cloned().unwrap_or_default()) {
            self.set_left(i, &name, n);
        }
        // abilities.recharge_rolls: one roll per empty recharge-on-roll ability.
        let waiting: Vec<String> = self.s["units"][i].get("recharging").and_then(Value::as_array)
            .map(|l| l.iter().filter_map(Value::as_str).map(String::from).collect()).unwrap_or_default();
        for name in waiting {
            let r = self.sheets[i]["rules"][name.as_str()]["recharge"].clone();
            let (Some(dice), Some(min)) = (r["roll"].as_str(), r["min"].as_i64()) else {
                return unsupported("recharging abilities");
            };
            let value = self.roll(dice)?;
            let recharged = value >= min;
            self.event(json!({"actor": i, "recharge": name, "roll": value, "recharged": recharged}));
            if recharged {
                if let Some(list) = self.s["units"][i]["recharging"].as_array_mut() {
                    if let Some(p) = list.iter().position(|x| x == &json!(name)) {
                        list.remove(p);
                    }
                }
            }
        }
        // abilities.Turn.snap_out: before it is known whether i can act.
        self.snap_out(i)?;
        let cannot_act = self.begin_own_turn(i)? || self.helpless_except_snare(i)
            || self.mod_sum(i, "dazed") > 0 || self.mod_sum(i, "ffg_stunned") > 0
            || self.mod_sum(i, "forgo_turn") != 0;
        let skipped = cannot_act || self.s["units"][i].get("snare").is_some();
        if skipped && self.trace {
            let mut causes: Vec<String> =
                if self.nb(i, "incapacitated") { vec!["incapacitated".into()] } else { vec![] };
            if self.s["units"][i].get("snare").is_some() {
                causes.push("snare".into());
            }
            for m in self.s["units"][i]["mods"].as_array().into_iter().flatten() {
                if matches!(m["stat"].as_str(), Some("skip" | "dazed" | "ffg_stunned" | "forgo_turn")) && m["value"].as_i64().unwrap_or(0) > 0 {
                    causes.push(m["group"].as_str().unwrap_or("").to_string());
                }
            }
            causes.sort();
            causes.dedup();
            self.event(json!({"actor": i, "turn_suppression": causes}));
        }
        if skipped && self.s["units"][i].get("casting").is_some() {
            self.casting_lost(i, "turn lost");
        }
        // Combat Expertise and Power Attack declarations.
        let bab = self.sheets[i]["card"]["bab"].as_i64().unwrap_or(0);
        let expertise = integer(plan.get("expertise").unwrap_or(&json!(0)), 0, 5_i64.min(bab.max(0)))?;
        self.pending_expertise = None;
        if expertise != 0 {
            let label = plan.get("main").cloned().unwrap_or(Value::Null);
            let melee = label.as_str().is_some_and(|l| {
                self.sheets[i]["rules"].get(l).is_some_and(|r| r.get("melee_attack_action") == Some(&json!(true)))
            });
            if skipped || !melee {
                return reject("Combat Expertise requires a named melee attack action");
            }
            // abilities.Turn.feat_receipt: the passing row's hash, empty or not.
            let row = self.sheets[i].get("feat_checks").and_then(Value::as_array).and_then(|rows| {
                rows.iter().find(|r| {
                    r["name"].as_str().is_some_and(|n| n.to_lowercase() == "combat expertise") && r["status"] == json!("pass")
                })
            }).cloned();
            let Some(row) = row else {
                return reject("requires qualified Combat Expertise");
            };
            let Some(source) = row.get("sha256").filter(|v| v.is_string()).cloned() else {
                return unsupported("feat receipt without a hash");
            };
            self.pending_expertise = Some((label.as_str().unwrap_or("").to_string(), expertise, source));
        }
        // Per-swing Power Attack: one amount per melee slot, capped by the sheet.
        let cap = self.sheets[i]["card"].get("per_swing_power_cap").and_then(Value::as_i64);
        let maximum = cap.map_or(bab.max(0), |c| c.min(bab.max(0)));
        let amount = plan.get("power_attack").cloned().unwrap_or(json!(0));
        let declared = if let Some(list) = amount.as_array() {
            if cap.is_none() {
                return reject("sheet does not grant per-swing Power Attack");
            }
            let mut out = Vec::new();
            for n in list {
                out.push(json!(integer(n, 0, maximum)?));
            }
            Value::Array(out)
        } else {
            json!(integer(&amount, 0, maximum)?)
        };
        let truthy = declared.as_array().map_or_else(|| declared != json!(0), |l| !l.is_empty());
        if truthy {
            if skipped {
                return reject("cannot declare Power Attack on a lost turn");
            }
            let qualified = self.sheets[i]
                .get("feat_checks")
                .and_then(Value::as_array)
                .is_some_and(|rows| {
                    rows.iter().any(|r| {
                        r["name"].as_str().is_some_and(|n| n.to_lowercase() == "power attack")
                            && r["status"] == json!("pass")
                    })
                });
            if !qualified {
                return reject("requires qualified Power Attack");
            }
            let row = self.sheets[i]["feat_checks"]
                .as_array()
                .and_then(|rows| {
                    rows.iter().find(|r| {
                        r["name"].as_str().is_some_and(|n| n.to_lowercase() == "power attack") && r["status"] == json!("pass")
                    })
                })
                .cloned()
                .unwrap_or(Value::Null);
            let Some(receipt) = row.get("sha256").filter(|v| v.is_string()).cloned() else {
                return unsupported("feat receipt without a hash");
            };
            self.s["units"][i]["power_attack"] = declared.clone();
            self.event(json!({"actor": i, "power_attack_declaration": declared, "source": receipt}));
        }
        // abilities.Turn.entangle_tick: the entanglements this actor laid,
        // before its persistent areas act.
        self.entangle_tick(i, false)?;
        // roster.Turn.start_effects: each sustained spell resumes on its
        // target; one out of range or sight still spends its round. The
        // survivors are queued again one by one, after anything cast meanwhile.
        self.started = Some((i, self.checkpoints.len(), Vec::new()));
        let before: Vec<String> = self.s["units"][i].as_object().map_or_else(Vec::new, |u| u.keys().cloned().collect());
        let pending = self.s["units"][i].as_object_mut().and_then(|u| u.remove("ongoing"));
        for entry in pending.and_then(|p| p.as_array().cloned()).unwrap_or_default() {
            let j = entry["target"].as_u64().expect("checked ongoing target") as usize;
            if !self.present(i) || !self.present(j) {
                continue;
            }
            self.bind(i, j);
            let name = entry["name"].as_str().expect("checked ongoing name").to_string();
            let spec = self.s["actors"][i]["sustain"][name.as_str()].clone();
            let range = spec["range"].as_f64().expect("checked sustain range");
            let open = self.clear(&self.s["actors"][i]["position"], &self.s["actors"][j]["position"], &["solid", "barrier"]);
            if self.distance(i) <= range
                && open
                && (!crate::turn::truthy(spec.get("sight").unwrap_or(&Value::Null)) || self.sees(i, j))
            {
                self.event(json!({"actor": i, "ongoing": name, "target": j}));
                for e in spec["effects"].as_array().cloned().unwrap_or_default() {
                    if self.present(j) && !self.done() {
                        self.effect(i, &e)?;
                    }
                }
            }
            let left = entry["left"].as_i64().expect("checked ongoing rounds") - 1;
            if left != 0 && self.present(j) {
                let unit = self.s["units"][i].as_object_mut().expect("validated unit");
                let ongoing = unit.entry("ongoing").or_insert_with(|| json!([]));
                ongoing.as_array_mut().expect("kernel ongoing list").push(json!({"name": name, "target": j, "left": left}));
            }
        }
        // Keys the round added (bind's dreams) sit before the requeued spells.
        let added: Vec<String> = self.s["units"][i]
            .as_object()
            .map_or_else(Vec::new, |u| u.keys().filter(|k| *k != "ongoing" && !before.contains(k)).cloned().collect());
        if let Some(started) = self.started.as_mut() {
            started.2 = added;
        }
        self.target = None;
        // roster.Turn.start_effects: each persistent area this actor laid in
        // an earlier round and that lasts into this one acts again, and each
        // "occupant" area of a present enemy that lasts this round acts on
        // this actor if it is inside, in the order they were laid.
        let round = self.round;
        let count = self.s.get("zones").and_then(Value::as_array).map_or(0, Vec::len);
        for index in 0..count {
            let zone = &self.s["zones"][index];
            let Some(owner) = zone.get("owner").and_then(Value::as_u64).map(|o| o as usize) else {
                continue;
            };
            let start = zone["start"].as_i64().unwrap_or(1);
            let end = zone["end"].as_i64().unwrap_or(i64::MAX);
            let moves = zone.get("drift").is_some() || zone.get("seek").is_some();
            let occupant = zone.get("pulse") == Some(&json!("occupant"));
            if owner == i && start < round && round <= end && moves {
                self.move_area(i, index)?;
            }
            if occupant {
                if owner != i && self.present(owner) && start <= round && round <= end {
                    self.area_tick(owner, index, Some(i))?;
                }
            } else if owner == i && start < round && round <= end {
                self.area_tick(i, index, None)?;
            }
        }
        // A held grapple pulses at the holder's turn start, or ends.
        if let Some(hold) = self.s["units"][i].get("holding").cloned() {
            let target = hold["target"].as_u64().map(|t| t as usize).filter(|&t| t < self.ids.len());
            let Some(target) = target else {
                return unsupported("grapple hold");
            };
            if !self.present(target) || skipped {
                self.release(i);
            } else {
                self.bind(i, target);
                self.effect(i, &hold["pulse"])?;
            }
        }
        self.dot_tick(i)?;
        self.retest_tick(i)?;
        self.critical_upkeep(i)?;
        self.instinct_upkeep(i)?;
        self.fear_upkeep(i)?;
        pain = self.pain_scan(&pain)?;
        self.pin_engaged(i)?;
        if let Some(stat) = snare_choice {
            if let Some(rating) = self.s["units"][i]["snare"].as_i64() {
                if !cannot_act && !self.done() {
                    self.snare_escape(i, stat, rating)?;
                }
            }
        }
        // abilities ON_FIRE: the burning creature's turn went on screaming
        // or on putting the flames out.
        let fire_turn = self.s["units"][i].as_object_mut().and_then(|u| u.remove("fire_turn")).is_some();
        if !skipped && !self.done() && self.s["units"][i].get("snare").is_none() && !fire_turn {
            let spent_main = self.prepare_action(&mut plan)?;
            let spent_main = self.transition(&plan, spent_main)?;
            self.phase_start(i);
            self.fire(i, "start", None)?;
            for w in ["swift", "main"] {
                if spent_main && w == "main" {
                    continue;
                }
                let declared = plan.get(w).cloned().unwrap_or(json!("auto"));
                if declared == json!("pass") || self.done() || self.disabled(i) {
                    continue;
                }
                let chosen = if declared == json!("auto") || declared.is_null() {
                    None
                } else {
                    Some(declared)
                };
                self.fire(i, w, chosen)?;
            }
            // A recovery maneuver readies every expended maneuver once the
            // turn's main action has been used.
            if self.pending_recovery && !self.disabled(i) && !self.done() {
                let acted = self.events.iter().any(|e| e.get("time") == Some(&json!("main")) && e.get("actor") == Some(&json!(i)));
                if !acted {
                    return reject("recovery requires a main action");
                }
                self.s["units"][i]["spent"] = json!([]);
            }
            let unfinished = self.s["units"][i].get("casting").is_some_and(|c| c["turn"] != self.s["units"][i]["turns"]);
            if unfinished {
                self.casting_lost(i, "no concentration");
            }
            self.fire(i, "end", None)?;
            self.phase_end(i);
        }
        // Opponents' end-of-turn windows.
        if self.present(i) {
            for j in self.enemies(i) {
                self.bind(i, j);
                self.fire(j, "opponent_end", None)?;
            }
        }
        self.expire(i, "end")?;
        self.pin_escape(i)?;
        self.end_own_turn(i)?;
        self.warp_upkeep(i, &hp_start)?;
        self.pain_scan(&pain)?;
        let index = self.s["index"].as_u64().unwrap_or(0);
        self.s["index"] = json!(index + 1);
        self.close_turn(i, json!({"actor": i, "skipped": skipped}), skipped)
    }

    /// roster.Turn.run after the abilities turn: the activity record, the
    /// Concentration a summoning caster owes for damage, the timeline turn
    /// (keeping a Ready declared this turn) and the encounter's end.
    fn close_turn(&mut self, i: usize, head: Value, skipped: bool) -> R<Value> {
        if self.sensing {
            self.record_activity(i);
        }
        self.maintain_weapon_boons()?;
        self.casting_concentration()?;
        if self.s.get("timeline").is_some() {
            let held = self.s["held"].get(&self.ids[i]).cloned();
            if self.declaration.is_some() && held.is_none() && !skipped && !self.done() {
                return reject("Ready requires available main");
            }
            let when = held.map_or(Value::Null, |h| h["when"].clone());
            self.clock(json!({"op": "finish", "ready": when}))?;
            let order: Vec<Value> = self.s["timeline"]["order"]
                .as_array()
                .cloned()
                .unwrap_or_default()
                .iter()
                .map(|k| json!(self.ids.iter().position(|x| Some(x.as_str()) == k.as_str()).unwrap_or(0)))
                .collect();
            self.s["order"] = Value::Array(order);
        }
        self.sync_shared();
        self.drop_dreams();
        self.done();
        let mut log = head;
        log["dice"] = json!(self.dice);
        log["events"] = json!(self.events);
        log["round"] = json!(self.round);
        log["id"] = json!(self.ids[i]);
        Ok(log)
    }

    /// roster.run's write-back: each sharer's stored hp, nonlethal and shared
    /// balances take the owner's live values.
    fn sync_shared(&mut self) {
        let mut s = std::mem::take(&mut self.s);
        self.project_shared(&mut s);
        self.s = s;
    }
    fn project_shared(&self, s: &mut Value) {
        for i in 0..self.n {
            let o = self.hp_owner[i];
            if o != i {
                for f in ["hp", "nonlethal"] {
                    s["units"][i]["native"][f] = s["units"][o]["native"][f].clone();
                }
            }
            for (k, j) in &self.pool_owner[i] {
                let j = j.as_u64().unwrap_or(0) as usize;
                s["units"][i]["left"][k.as_str()] = s["units"][j]["left"][k.as_str()].clone();
            }
        }
    }

    /// roster.Turn.record_activity, for the senses that read it.
    fn record_activity(&mut self, i: usize) {
        let mine: Vec<&Value> = self.events.iter().filter(|e| e.get("actor") == Some(&json!(i))).collect();
        let fired: Vec<String> =
            mine.iter().filter_map(|e| e.get("ability").and_then(Value::as_str).map(String::from)).collect();
        let feet = pysum(
            &mine
                .iter()
                .filter(|e| e.get("move").is_some())
                .map(|e| e.get("feet").map_or((0.0, true), |f| (f.as_f64().unwrap_or(0.0), is_int(f))))
                .collect::<Vec<_>>(),
        );
        let feet_json = if mine.iter().filter(|e| e.get("move").is_some()).all(|e| e.get("feet").map_or(true, is_int)) {
            json!(feet as i64)
        } else {
            json!(feet)
        };
        let speaking = fired.iter().any(|n| self.rule(i, n).get("verbal") == Some(&json!(true)));
        let speed = {
            let base = self.s["actors"][i]
                .get("mobility")
                .and_then(|m| m.get(self.s["units"][i]["form"].as_str().unwrap_or("")))
                .and_then(|m| m.get("speed"))
                .or_else(|| self.s["actors"][i].get("speed"))
                .cloned()
                .unwrap_or(json!(0));
            // roster.Turn.land_speed(haste=False): "speed" modifiers only.
            let mods = self.s["units"][i]["mods"].as_array().cloned().unwrap_or_default();
            match land_speed(base.as_f64().unwrap_or(0.0), &mods, false) {
                Some(v) if is_int(&base) => json!(v as i64),
                Some(v) => json!(v),
                None => base,
            }
        };
        let record = json!({
            "index": self.s["index"],
            "feet": feet_json,
            "speed": speed,
            "combat": !fired.is_empty(),
            "speaking": speaking,
            "physical": !fired.is_empty() || feet != 0.0,
            "silent": self.s["actors"][i].get("audible") == Some(&json!(false)),
        });
        let id = self.ids[i].clone();
        if self.s.get("activity").is_none() {
            self.s["activity"] = json!({});
        }
        self.s["activity"][id] = record;
    }

    /// roster.Turn.summon: the declared creature starts arriving next round.
    fn summon(&mut self, i: usize, e: &Value) -> R<()> {
        let me = json!(self.ids[i]);
        // roster.Turn.summon: the first pending creature in the mapping's
        // order, and the summoning rule that fired.
        let pending: Vec<String> = self
            .summon_keys
            .iter()
            .filter(|k| {
                let r = &self.s["summons"][k.as_str()];
                r["by"] == me && r["state"] == json!("pending")
            })
            .cloned()
            .collect();
        if pending.is_empty() {
            return reject("no declared creature to summon");
        }
        // The rule that fired (fire names it), else the sheet's first
        // summoning rule.
        let fired = e.get("_rule").and_then(Value::as_str).map(String::from);
        let rule = match (&fired, &self.summon_rules) {
            (Some(name), _) => Some(name.clone()),
            (None, Some(lists)) => lists[i].first().cloned(),
            (None, None) => {
                let rules: Vec<String> = self.sheets[i]["rules"]
                    .as_object()
                    .map(|r| {
                        r.iter()
                            .filter(|(_, r)| {
                                r["effects"].as_array().is_some_and(|x| x.iter().any(|x| x["op"] == json!("summon")))
                            })
                            .map(|(k, _)| k.clone())
                            .collect()
                    })
                    .unwrap_or_default();
                match rules.as_slice() {
                    [rule] => Some(rule.clone()),
                    _ => return unsupported("summoning rules without their sheet order"),
                }
            }
        };
        let Some(rule) = rule else {
            return unsupported("summoning without a summoning rule");
        };
        let rule = &rule;
        if self.s["actors"][i]["spells"].get(rule).is_none() {
            return unsupported("summoning without a spell record");
        }
        // roster.Turn.summon: SUMMON_COUNT pending creatures, one by default.
        let mut count = 1;
        if let Some(c) = e.get("count") {
            count = self.roll_value(c)?;
            self.event(json!({"actor": i, "summon_count": count}));
        }
        let from = self.round + 1;
        for key in pending.iter().take(count.max(0) as usize) {
            let r = &mut self.s["summons"][key];
            r["state"] = json!("casting");
            r["rule"] = json!(rule);
            r["from"] = json!(from);
            r["duration"] = e["duration"].clone();
            if let Some(c) = e.get("concentration") {
                r["concentration"] = c.clone();
            }
            self.event(json!({"actor": i, "summoning": key, "arrives": from}));
        }
        self.watch[i] = Some(Vec::new());
        Ok(())
    }

    /// roster.Turn.dismiss: end the caster's active creature from rule
    /// `e["rule"]`, the first in the encounter's summons order that is
    /// present and within range. It draws no dice.
    fn dismiss(&mut self, i: usize, e: &Value) -> R<()> {
        let shape = e.as_object().is_some_and(|m| {
            m.len() == 3 && m["rule"].is_string() && (m["range"].is_i64() || m["range"].is_u64())
        });
        if !shape {
            return unsupported("dismiss effect");
        }
        let me = json!(self.ids[i]);
        let active: Vec<(String, usize)> = self
            .summon_keys
            .iter()
            .filter_map(|key| {
                let r = &self.s["summons"][key.as_str()];
                let k = self.ids.iter().position(|x| x == key)?;
                (r["by"] == me && r["rule"] == e["rule"] && self.summoned(k) && r["state"] == json!("active"))
                    .then(|| (key.clone(), k))
            })
            .collect();
        if active.is_empty() {
            return reject("no active summons to dismiss");
        }
        let range = e["range"].as_f64().unwrap_or(0.0);
        let Some((key, _)) = active.into_iter().find(|&(_, k)| self.same_plane(i, k) && self.dist(i, k) <= range) else {
            return reject("dismissal out of range");
        };
        let round = self.round;
        let r = &mut self.s["summons"][key.as_str()];
        r["state"] = json!("dismissed");
        r["until"] = json!(round);
        self.event(json!({"actor": i, "dismissed": key}));
        Ok(())
    }

    /// roster.Turn.complete_summons, at the caster's turn.
    fn complete_summons(&mut self, i: usize) {
        let me = json!(self.ids[i]);
        let keys: Vec<String> = self
            .summon_keys
            .iter()
            .filter(|k| {
                let r = &self.s["summons"][k.as_str()];
                r["by"] == me && r["state"] == json!("casting") && r["from"].as_i64().is_some_and(|f| f <= self.round)
            })
            .cloned()
            .collect();
        for key in keys {
            // roster.Turn.complete_summons re-reads present() per record.
            if self.present(i) && !self.disabled(i) {
                let r = &mut self.s["summons"][&key];
                let until = r["from"].as_i64().unwrap_or(0)
                    + r["duration"].as_i64().unwrap_or(0)
                    + r.get("concentration").and_then(Value::as_i64).unwrap_or(0);
                r["state"] = json!("active");
                r["until"] = json!(until);
                self.event(json!({"actor": i, "summoned": key, "until": until}));
            } else {
                self.s["summons"][&key]["state"] = json!("failed");
                self.event(json!({"actor": i, "summon_failed": key}));
            }
        }
    }

    fn bind_weapon_boon(&mut self, i: usize, effect: &Value) -> R<()> {
        let Some(name) = effect["_rule"].as_str().filter(|name| !py_blank(name)) else {
            return reject("a weapon boon must be cast directly");
        };
        let form = self.form(i);
        let Some(item) = form.get("item").filter(|item| truthy(item)).cloned() else {
            return reject("weapon boon requires a sourced equipped weapon");
        };
        if form.get("item_source").is_none() {
            return reject("weapon boon requires a sourced equipped weapon");
        }
        self.s["units"][i]["weapon_boon"] = json!({
            "item": item, "rule": name, "until": self.round + effect["rounds"].as_i64().unwrap_or(10),
            "kind": effect["kind"], "value": effect["value"], "level": effect["level"],
            "concentration": effect["concentration"],
        });
        for label in ["hit_effect", "mind_affecting"] {
            if let Some(value) = effect.get(label) {
                self.s["units"][i]["weapon_boon"][label] = value.clone();
            }
        }
        if !effect["concentration"].is_null() {
            self.watch[i] = Some(Vec::new());
        }
        self.event(json!({"actor": i, "weapon_boon": name, "item": item,
                           "kind": effect["kind"], "value": effect["value"]}));
        Ok(())
    }

    fn weapon_boon_rider(&mut self, i: usize, rule: &Value, effect: &Value) -> Option<Value> {
        if self.s["units"][i]["weapon_boon"]["until"].as_i64()? <= self.round
            || !self.alive(i) || self.helpless(i) {
            return None;
        }
        let boon = &self.s["units"][i]["weapon_boon"];
        let item = self.form(i).get("item").cloned()?;
        let forms = rule["forms"].as_array()?;
        if boon["item"] != item || forms.is_empty()
            || forms.iter().any(|f| self.sheets[i]["card"]["forms"][f.as_str().unwrap_or("")]["item"] != item)
            || ["spell", "touch", "damage_kind", "check_bonus"].iter().any(|key| effect.get(*key).is_some()) {
            return None;
        }
        let mut part = json!({"kind": boon["kind"], "value": boon["value"]});
        for label in ["hit_effect", "mind_affecting"] {
            if let Some(value) = boon.get(label) {
                part[label] = value.clone();
            }
        }
        Some(part)
    }

    fn thunder_boon_contact(&mut self, i: usize, j: usize, effect: &Value) -> R<bool> {
        if !self.displace_ground(i, j, 5.0, json!({"thunder_push": 5}))? {
            return Ok(false);
        }
        let reach = if effect["ranged"] == json!(true) {
            effect["max_range"].as_f64().unwrap_or(f64::INFINITY)
        } else {
            self.reach(i)
        };
        Ok(self.dist(i, j) > reach)
    }

    fn displace_ground(&mut self, i: usize, j: usize, feet: f64, mut event: Value) -> R<bool> {
        if !self.present(j) {
            return Ok(false);
        }
        let (a, b) = (self.pos(i), self.pos(j));
        let length = dist(a, b);
        let origin = self.s["actors"][j]["position"].clone();
        event["actor"] = json!(i);
        event["target"] = json!(j);
        event["origin"] = origin.clone();
        if length == 0.0 || a[2] != 0.0 || b[2] != 0.0 || !self.same_plane(i, j)
            || ["held_by", "holding", "entangled"].iter().any(|k| self.s["units"][j].get(*k).is_some()) {
            event["reason"] = json!("unresolved forced movement");
            self.event(event);
            return Ok(false);
        }
        let dest = [0, 1, 2].map(|k| py_round3(b[k] + feet * (b[k] - a[k]) / length));
        let destination = json!(dest);
        if self.occupied_passages(j, &origin, std::slice::from_ref(&destination), false).is_err() {
            event["reason"] = json!("occupied forced route");
            self.event(event);
            return Ok(false);
        }
        if !self.clear(&origin, &destination, &["solid", "barrier"])
            || (0..self.n).any(|k| k != j && self.present(k) && self.same_plane(j, k) && self.pos(k) == dest) {
            event["reason"] = json!("blocked forced route");
            self.event(event);
            return Ok(false);
        }
        self.s["actors"][j]["position"] = destination.clone();
        event["destination"] = destination.clone();
        self.event(event);
        self.enter_areas(j, &origin, &destination)?;
        Ok(true)
    }

    fn telekinetic_knockback(&mut self, i: usize, j: usize, spec: &Value) -> R<()> {
        if !self.present(j) {
            return Ok(());
        }
        if spec["large_target_exception"] == json!(true)
            && self.sheets[j]["card"]["effect_immunities"].as_array()
                .is_some_and(|items| items.contains(&json!("telekinetic knockback"))) {
            self.event(json!({"actor": i, "target": j, "telekinetic_knockback": "immune"}));
            return Ok(());
        }
        let metres = self.die(5)?;
        if self.displace_ground(i, j, metres as f64 * 3.28, json!({"telekinetic_knockback": metres}))? {
            self.s["units"][j]["prone"] = json!(true);
            self.event(json!({"actor": j, "prone": true, "source": "telekinetic knockback"}));
        }
        Ok(())
    }

    fn necrotic_boon_maximum(&mut self, j: usize, damage: i64, event: &mut Map<String, Value>) {
        if damage <= 0 {
            return;
        }
        let before = self.ni(j, "max_hp");
        let con = self.s["units"][j]["con_hp"].as_i64().unwrap_or(0);
        let mut result = json!({"damage": damage, "before": before});
        if self.hp_owner[j] != j || self.hp_owner.iter().filter(|&&owner| owner == j).count() > 1 {
            result["reason"] = json!("shared HP maximum");
        } else if event.get("nonlethal_damage").is_some_and(truthy) {
            result["reason"] = json!("nonlethal damage");
        } else if damage >= before.min(before - con) {
            result["reason"] = json!("maximum would reach zero");
        } else {
            self.set_nat(j, "max_hp", json!(before - damage));
            let total = self.s["units"][j]["permanent_hp_loss"].as_i64().unwrap_or(0);
            self.s["units"][j]["permanent_hp_loss"] = json!(total + damage);
            result["after"] = json!(before - damage);
        }
        event.insert("necrotic_boon".into(), result);
    }

    fn maintain_weapon_boons(&mut self) -> R<()> {
        for i in 0..self.n {
            let boon = self.s["units"][i]["weapon_boon"].clone();
            let Some(until) = boon["until"].as_i64() else { continue; };
            let concentration = boon["concentration"].as_i64();
            let mut reason = if self.round >= until {
                Some("duration")
            } else if concentration.is_some() && (!self.alive(i) || self.helpless(i)) {
                Some("incapacitated")
            } else { None };
            if let (None, Some(concentration)) = (reason, concentration) {
                for damage in self.watch[i].clone().unwrap_or_default() {
                    let dc = 10 + damage + boon["level"].as_i64().expect("validated slot level");
                    let skill_mod = self.skill_mod(i, "concentration");
                    let total = self.die(20)? + concentration + skill_mod;
                    let mut event = json!({"actor": i, "concentration": total, "dc": dc, "maintained": boon["rule"]});
                    if skill_mod != 0 {
                        event["skill_mod"] = json!(skill_mod);
                    }
                    self.event(event);
                    if total < dc {
                        reason = Some("concentration");
                        break;
                    }
                }
            }
            if let Some(reason) = reason {
                self.s["units"][i].as_object_mut().expect("unit").remove("weapon_boon");
                self.event(json!({"actor": i, "weapon_boon_ended": boon["rule"], "reason": reason}));
            }
        }
        Ok(())
    }

    /// roster.Turn.casting_concentration: damage while a 1-round casting is
    /// under way, DC 10 + damage + spell level.
    fn casting_concentration(&mut self) -> R<()> {
        self.release_concentration();
        let records: Vec<(String, Value)> = self
            .summon_keys
            .iter()
            .map(|k| (k.clone(), self.s["summons"][k.as_str()].clone()))
            .filter(|(_, r)| r["state"] == json!("casting"))
            .collect();
        for (_key, r) in &records {
            let Some(i) = self.ids.iter().position(|x| Some(x.as_str()) == r["by"].as_str()) else {
                continue;
            };
            let rule = r["rule"].as_str().unwrap_or("").to_string();
            let spell = self.s["actors"][i]["spells"][&rule].clone();
            let (level, bonus) = (spell["level"].as_i64().unwrap_or(0), spell["concentration"].as_i64().unwrap_or(0));
            for damage in self.watch[i].take().unwrap_or_default() {
                let dc = 10 + damage + level;
                let skill_mod = self.skill_mod(i, "concentration");
                let total = self.die(20)? + bonus + skill_mod;
                let mut e = json!({"actor": i, "concentration": total, "dc": dc, "interrupted": rule});
                if skill_mod != 0 {
                    e["skill_mod"] = json!(skill_mod);
                }
                self.event(e);
                if total < dc {
                    // The casting is lost with every creature it brings.
                    for other in self.summon_keys.clone() {
                        let lost = &self.s["summons"][other.as_str()];
                        if lost["by"] == r["by"] && lost["state"] == json!("casting") {
                            self.s["summons"][other.as_str()]["state"] = json!("failed");
                            self.event(json!({"actor": i, "summon_failed": other, "reason": "concentration"}));
                        }
                    }
                    break;
                }
            }
        }
        self.held_concentration()?;
        let round = self.round;
        for (_, r) in self.s.get("summons").and_then(Value::as_object).cloned().unwrap_or_default() {
            if r["state"] == json!("casting") || held_record(&r, round) {
                if let Some(k) = self.ids.iter().position(|x| Some(x.as_str()) == r["by"].as_str()) {
                    self.watch[k] = Some(Vec::new());
                }
            }
        }
        Ok(())
    }

    /// roster.Turn.held.
    fn held(&self, key: &str) -> bool {
        self.s.get("summons").and_then(|m| m.get(key)).is_some_and(|r| held_record(r, self.round))
    }

    /// roster.Turn.release_summons: the creature stays the rule's concentration
    /// rounds more, within its limit.
    fn release_summons(&mut self, i: usize, key: &str, reason: &str) {
        let round = self.round;
        let r = &mut self.s["summons"][key];
        let until = r["until"].as_i64().unwrap_or(0).min(round + r["concentration"].as_i64().unwrap_or(0));
        r["until"] = json!(until);
        r["concentration"] = Value::Null;
        self.event(json!({"actor": i, "released": key, "until": until, "reason": reason}));
    }

    /// roster.Turn.release_concentration: a killed caster, or one that fired
    /// a main-time rule on its own turn, stops concentrating.
    fn release_concentration(&mut self) {
        let me = json!(self.i);
        let acted = self.events.iter().any(|e| {
            e.get("actor") == Some(&me) && e.get("ability").is_some() && e.get("time") == Some(&json!("main"))
        });
        for key in self.summon_keys.clone() {
            if !self.held(&key) {
                continue;
            }
            let by = self.s["summons"][key.as_str()]["by"].clone();
            let Some(i) = self.ids.iter().position(|x| Some(x.as_str()) == by.as_str()) else {
                continue;
            };
            if !self.alive(i) {
                self.release_summons(i, &key, "killed");
            } else if i == self.i && acted {
                self.release_summons(i, &key, "action");
            }
        }
    }

    /// roster.Turn.held_concentration: damage to a concentrating caster,
    /// DC 10 + damage + spell level; a failure releases all it holds.
    fn held_concentration(&mut self) -> R<()> {
        for key in self.summon_keys.clone() {
            if !self.held(&key) {
                continue;
            }
            let r = self.s["summons"][key.as_str()].clone();
            let Some(i) = self.ids.iter().position(|x| Some(x.as_str()) == r["by"].as_str()) else {
                continue;
            };
            let rule = r["rule"].as_str().unwrap_or("").to_string();
            let spell = self.s["actors"][i]["spells"][&rule].clone();
            let (level, bonus) = (spell["level"].as_i64().unwrap_or(0), spell["concentration"].as_i64().unwrap_or(0));
            for damage in self.watch[i].take().unwrap_or_default() {
                let dc = 10 + damage + level;
                let skill_mod = self.skill_mod(i, "concentration");
                let total = self.die(20)? + bonus + skill_mod;
                let mut e = json!({"actor": i, "concentration": total, "dc": dc, "maintained": rule});
                if skill_mod != 0 {
                    e["skill_mod"] = json!(skill_mod);
                }
                self.event(e);
                if total < dc {
                    for other in self.summon_keys.clone() {
                        if self.s["summons"][other.as_str()]["by"] == r["by"] && self.held(&other) {
                            self.release_summons(i, &other, "concentration");
                        }
                    }
                    break;
                }
            }
        }
        Ok(())
    }

    /// roster.step's probe: a summons can expire at the next turn's round
    /// boundary and leave a side with nobody present.
    fn settle(&mut self) {
        if self.s.get("summons").is_none() || !self.s["winner"].is_null() {
            return;
        }
        let index = self.s["index"].as_u64().unwrap_or(0);
        let round = match self.s.get("timeline") {
            Some(tl) => tl["round"].as_i64().unwrap_or(1),
            None => 1 + (index / self.n as u64) as i64,
        };
        let saved = self.round;
        self.round = round;
        self.done();
        self.round = saved;
    }

    fn begin_own_turn(&mut self, k: usize) -> R<bool> {
        if self.nb(k, "own_turn_active") {
            return reject(format!("{}: own turn already active", self.name(k)));
        }
        self.set_nat(k, "own_turn_active", json!(true));
        let delta = self.ni(k, "stance_defense_delta");
        let defense = self.ni(k, "defense_value");
        self.set_nat(k, "defense_value", json!(defense - delta));
        self.set_nat(k, "stance_defense_delta", json!(0));
        self.set_nat(k, "stance", Value::Null);
        self.set_nat(k, "all_out", json!(false));
        Ok(self.nb(k, "incapacitated"))
    }

    fn end_own_turn(&mut self, k: usize) -> R<()> {
        if !self.nb(k, "own_turn_active") {
            return reject(format!("{}: no own turn active", self.name(k)));
        }
        let out = self.op(
            "finish",
            json!({
                "completed": self.nat(k, "own_turns_completed"),
                "active": true,
                "expiry": self.nat(k, "critical_expires_after_own_turn"),
                "suppressed": self.nb(k, "incapacitated"),
            }),
        )?;
        self.set_nat(k, "own_turns_completed", out[0].clone());
        self.set_nat(k, "own_turn_active", json!(false));
        self.set_nat(k, "incapacitated", out[1].clone());
        self.set_nat(k, "critical_expires_after_own_turn", out[2].clone());
        Ok(())
    }

    fn order(&self) -> Vec<usize> {
        self.s["order"]
            .as_array()
            .map(|o| o.iter().filter_map(|x| x.as_u64().map(|x| x as usize)).collect())
            .unwrap_or_default()
    }

    /// One initiative-timeline transition on the kernel scheduler.
    fn clock(&mut self, action: Value) -> R<Value> {
        let seen = self.ops.entry("clock").or_insert(json!(0));
        *seen = json!(seen.as_u64().unwrap_or(0) + 1);
        let (state, result) = crate::clock(&self.s["timeline"], action).map_err(Stop::Rejected)?;
        self.s["timeline"] = state;
        Ok(result)
    }

    /// roster.Turn.run: the Ready declaration checks, in the reference order.
    fn declare_ready(&mut self, i: usize, r: &Value, plan: &Map<String, Value>) -> R<()> {
        let shape = r.as_object().is_some_and(|r| {
            let keys: Vec<&str> = r.keys().map(String::as_str).collect();
            keys == ["action", "against", "when"] || keys == ["action", "against", "when", "within"]
        });
        if !shape {
            return reject("bad Ready");
        }
        if plan.contains_key("main") || plan.get("exit").is_some_and(truthy) {
            return reject("Ready spends main");
        }
        let Some(j) = r["against"].as_str().and_then(|a| self.ids.iter().position(|x| x == a)) else {
            return reject("unknown trigger actor");
        };
        if j == i || !self.present(j) || !self.sees(i, j) {
            return reject("unavailable trigger actor");
        }
        match &r["when"] {
            Value::String(w) => {
                let time = self.rule(j, w).get("time").and_then(Value::as_str);
                if w != "@move" && !matches!(time, Some("main" | "swift")) {
                    return reject("invalid trigger");
                }
            }
            Value::Array(_) | Value::Object(_) => return unsupported("unhashable Ready trigger"),
            _ => return reject("invalid trigger"),
        }
        let action = &r["action"];
        let policy = self.sheets[i]["card"]["policy"].as_array().is_some_and(|p| p.contains(action));
        if !(self.standard(i).contains(action) && policy) {
            return reject("Ready needs standard action");
        }
        if let Some(w) = r.get("within") {
            integer(w, 0, 100000)?;
        }
        self.declaration = Some(r.clone());
        Ok(())
    }

    /// roster.Turn.charge_route.
    fn charge_route(&mut self, i: usize, plan: &Map<String, Value>) -> R<()> {
        let conflicts = ["path", "toward", "stride", "shadow", "withdraw", "tumble",
                         "form", "retrieve", "exit", "ready", "expertise", "note_scent"];
        if plan["charge"] != json!(true) || conflicts.iter().any(|k| plan.contains_key(*k)) {
            return reject("charge needs one straight move and a melee attack");
        }
        let Some(main) = plan.get("main").and_then(Value::as_str) else {
            return reject("charge requires an ordinary melee attack");
        };
        let rule = self.rule(i, main);
        if !charge_rule(rule, &self.s["units"][i]) {
            return reject("charge requires an ordinary melee attack");
        }
        let Some(j) = plan.get("target").and_then(Value::as_str)
            .and_then(|target| self.ids.iter().position(|id| id == target))
            .filter(|j| self.enemies(i).contains(j) && self.sees(i, *j))
        else {
            return reject("charge requires a visible enemy");
        };
        let origin = self.pos(i);
        let goal = self.pos(j);
        let Some(dest) = point(&plan["move"]) else {
            return reject("expected finite [x,y,z]");
        };
        let reach = self.reach(i);
        let distance = dist(origin, goal) - reach;
        if origin[2] != 0.0 || dest[2] != 0.0 || goal[2] != 0.0 || distance < 10.0 - 1e-9
            || (dist(origin, dest) - distance).abs() > 1e-6
            || (dist(dest, goal) - reach).abs() > 1e-6 {
            return reject("charge must move at least 10 feet to the nearest space in reach");
        }
        let lame = self.nat(i, "crippled").as_array().is_some_and(|limbs| {
            limbs.iter().any(|limb| limb.as_str().is_some_and(|name| name.contains("Leg")))
        });
        if self.s["units"][i]["statuses"].as_array().is_some_and(|s| s.contains(&json!("entangled")))
            || lame || !self.clear(
            &self.s["actors"][i]["position"], &plan["move"],
            if truthy(&self.sheets[i]["card"]["crawler"]) {
                &["solid", "barrier", "solid_fog"][..]
            } else {
                &["solid", "barrier", "rough", "solid_fog"][..]
            },
        ) {
            return reject("charge path is obstructed");
        }
        for k in 0..self.n {
            if k == i || k == j || !self.alive(k) || !self.same_plane(i, k) {
                continue;
            }
            let centre = self.pos(k);
            if dist(origin, centre) + dist(centre, dest) <= distance + 1e-6 {
                return reject("charge path is occupied");
            }
            if let Some(half) = self.s["actors"][k].get("occupied_half").and_then(coords) {
                let low = std::array::from_fn(|c| centre[c] - half[c]);
                let high = std::array::from_fn(|c| centre[c] + half[c]);
                if interval(origin, dest, low, high, None, [false; 3], [false; 3])
                    .is_some_and(|(lo, hi)| lo != hi) {
                    return reject("charge path is occupied");
                }
            }
        }
        self.charge_attack = Some(main.to_string());
        self.effect(i, &json!({"op": "mod", "stat": "ac", "value": -2, "until": "start", "group": "charge.ac"}))?;
        self.event(json!({"actor": i, "charge": self.ids[j], "attack_bonus": 2 + self.mod_sum(i, "charge_accuracy")}));
        Ok(())
    }

    /// roster.Turn.prepare_action: an optional route, then choose and bind
    /// the target. Returns whether the main action was spent moving.
    fn prepare_action(&mut self, plan: &mut Map<String, Value>) -> R<bool> {
        let i = self.i;
        let mut spent = false;
        // roster.Turn.prepare_action: designated Dodge and adjudicated flank.
        for key in ["dodge_target", "flanking"] {
            let Some(v) = plan.get(key).cloned() else { continue };
            let Some(j) = v.as_str().and_then(|v| self.ids.iter().position(|id| id == v)) else {
                return reject("unknown designated opponent");
            };
            if !self.enemies(i).contains(&j) || !self.sees(i, j) {
                return reject("unavailable designated opponent");
            }
            if key == "dodge_target" {
                // abilities.Turn.feat_receipt: the passing row's hash, empty or not.
                let row = self.sheets[i].get("feat_checks").and_then(Value::as_array).and_then(|rows| {
                    rows.iter().find(|r| r["name"].as_str().is_some_and(|n| n.to_lowercase() == "dodge") && r["status"] == json!("pass"))
                }).cloned();
                let Some(row) = row else {
                    return reject("requires qualified Dodge");
                };
                let Some(source) = row.get("sha256").filter(|v| v.is_string()).cloned() else {
                    return unsupported("feat receipt without a hash");
                };
                self.s["units"][i]["dodge_target"] = json!(j);
                self.event(json!({"actor": i, "dodge_target": self.ids[j], "source": source}));
            } else {
                self.flanking_pair = Some((i, j));
                self.event(json!({"actor": i, "adjudicated_flank": self.ids[j]}));
            }
        }
        let unit = &self.s["units"][i];
        if (immobile(unit) || unit.get("holding").is_some())
            && ["path", "move", "shadow"].iter().any(|k| plan.contains_key(*k))
        {
            return reject("held movement");
        }
        // roster.Turn.prepare_action: standing up from prone spends the move and provokes.
        if self.s["units"][i].get("prone") == Some(&json!(true)) {
            if ["path", "move", "retrieve"].iter().any(|k| plan.contains_key(*k)) {
                return reject("standing spends move");
            }
            let at = self.pos(i);
            self.provoke_threats(i, at, &mut Vec::new(), "stand up from prone", None, false)?;
            if !self.present(i) || self.disabled(i) || self.done() {
                self.event(json!({"actor": i, "cancelled": "stand up from prone"}));
                return Ok(true);
            }
            if let Some(u) = self.s["units"][i].as_object_mut() {
                u.remove("prone");
            }
            self.moved = true;
            spent = self.standard(i).is_empty();
            self.event(json!({"actor": i, "stood": true}));
        }
        if self.condition(i).as_deref() == Some("staggered") && plan.contains_key("stride") {
            return reject("staggered: extra move action unavailable");
        }
        // roster.prepare_action: `toward` turns a straight-line advance into
        // the route (terrain.advance over no zones), which the move block runs.
        if let Some(toward) = plan.get("toward").cloned() {
            if ["move", "path", "shadow", "stride"].iter().any(|k| plan.contains_key(*k)) {
                return reject("choose one route");
            }
            let unit = &self.s["units"][i];
            if immobile(unit) || unit.get("holding").is_some() || self.moved {
                return reject("movement unavailable");
            }
            self.under_ceiling(i, std::slice::from_ref(&toward))?;
            let speed = self.travel(i, false);
            let Some(end) = point(&toward) else {
                return reject("expected finite [x,y,z]");
            };
            let fly = self.travel(i, true);
            let start = self.pos(i);
            // terrain.route: without flight the goal must share the start's height.
            if fly == 0.0 && end[2] != start[2] {
                return reject("no route on supplied graph");
            }
            // terrain.advance: one leg, bisected to the allowance when short.
            let rate = if start[2] != 0.0 || end[2] != 0.0 { fly } else { speed };
            let rate = self.fogbound(&self.s["actors"][i]["position"], rate);
            if !(rate > 0.0) {
                return reject("movement mode unavailable");
            }
            let path = if dist(start, end) <= 1.0 * rate {
                json!([toward])
            } else {
                let (mut low, mut high) = (0.0f64, 1.0f64);
                for _ in 0..50 {
                    let mid = (low + high) / 2.0;
                    let p: P = std::array::from_fn(|c| start[c] + (end[c] - start[c]) * mid);
                    if dist(start, p) <= 1.0 * rate {
                        low = mid;
                    } else {
                        high = mid;
                    }
                }
                if low != 0.0 {
                    let p: Vec<f64> = (0..3).map(|c| start[c] + (end[c] - start[c]) * low).collect();
                    json!([p])
                } else {
                    json!([])
                }
            };
            plan.insert("path".into(), path);
        }
        // roster.prepare_action: a stride maneuver pays for an extra move
        // with the swift action, fired now against the chosen opponent.
        let stride = plan.get("stride").filter(|v| truthy(v)).cloned();
        let mut stride_used_for_route = false;
        if let Some(name) = &stride {
            if !["path", "move", "retrieve"].iter().any(|k| plan.contains_key(*k)) {
                return reject("extra move requires movement or retrieval");
            }
            let valid = name.as_str().is_some_and(|n| {
                let rule = self.rule(i, n);
                !rule.is_null() && rule.get("stride").is_some_and(truthy) && rule["time"] == json!("swift")
            }) && plan.get("swift").map_or(true, |v| v == "pass");
            if !valid {
                return reject("invalid extra move");
            }
            let j = match plan.get("target") {
                Some(t) => t.as_str().and_then(|t| self.ids.iter().position(|x| x == t)),
                None => self.enemies(i).into_iter().find(|&j| self.sees(i, j)),
            };
            let Some(j) = j.filter(|j| self.enemies(i).contains(j)) else {
                return reject("stride target");
            };
            self.bind(i, j);
            self.paying_stride = true;
            if !self.fire(i, "swift", Some(name.clone()))? {
                return reject("stride interrupted");
            }
            self.paying_stride = false;
            plan.insert("swift".into(), json!("pass"));
        }
        // roster.prepare_action: Shadow Step spends the swift action to
        // teleport between dark points. The kernel carries no zones, so no
        // point is dark and every declaration ends at "requires darkness".
        if let Some(shadow) = plan.get("shadow") {
            let Some(dest) = point(shadow) else {
                return reject("expected finite [x,y,z]");
            };
            let step = self.s["actors"][i].get("shadow_step").cloned().unwrap_or(json!(0));
            let Some(step) = real(&step) else {
                return unsupported("non-numeric shadow_step");
            };
            if !(self.swift && plan.get("swift").map_or(true, |v| v == "pass") && step > 0.0) {
                return reject("swift unavailable");
            }
            if dist(self.pos(i), dest) > step {
                return reject("shadow distance");
            }
            return reject("requires darkness");
        }
        if plan.contains_key("move") || plan.contains_key("path") {
            if plan.contains_key("move") && plan.contains_key("path") {
                return reject("choose one route");
            }
            // Withdrawal (PH p.143): a full-round move at double speed whose
            // first square does not provoke. Tumble (PH p.85): a full-round
            // move at half speed (full when accelerated, at -10) that rolls
            // against each threat instead of provoking.
            let flag = |k: &str| match plan.get(k) {
                None => Some(false),
                Some(Value::Bool(b)) => Some(*b),
                Some(_) => None,
            };
            let (Some(withdraw), Some(tumble)) = (flag("withdraw"), flag("tumble")) else {
                return reject("movement mode flag");
            };
            if withdraw && tumble {
                return reject("choose withdrawal or Tumble");
            }
            let charge = plan.contains_key("charge");
            if charge {
                self.charge_route(i, plan)?;
            }
            if withdraw || tumble {
                if self.condition(i).as_deref() == Some("staggered") {
                    return reject("staggered: full-round movement");
                }
                if stride.is_some() || plan.contains_key("form") {
                    return reject("full-round movement conflict");
                }
                let main = plan.get("main").cloned().unwrap_or(json!("pass"));
                if !(main == "pass" || main == "auto") {
                    return reject("full-round movement");
                }
                let lame = self.nat(i, "crippled").as_array().is_some_and(|c| {
                    c.iter().any(|l| l.as_str().is_some_and(|l| l.contains("Leg")))
                });
                if lame {
                    return reject("impaired movement mode");
                }
            }
            if tumble && self.s["actors"][i].get("tumble").is_none() && self.sheet_tumble(i)?.is_none() {
                return reject("missing Tumble skill");
            }
            let route: Vec<Value> = match plan.get("path") {
                Some(Value::Array(r)) if !r.is_empty() => r.clone(),
                Some(_) => return reject("empty route"),
                None => vec![plan["move"].clone()],
            };
            self.under_ceiling(i, &route)?;
            let origin = self.s["actors"][i]["position"].clone();
            // The route's length first (terrain.cost over math.dist). A point
            // that is not three numbers fails there in the reference with an
            // interpreter-specific message, so the kernel does not imitate it.
            let mut points = Vec::new();
            for dest in &route {
                match coords(dest) {
                    Some(p) => points.push(p),
                    None => return unsupported("route point other than three numbers"),
                }
            }
            let passages = self.occupied_passages(i, &origin, &route, tumble)?;
            // roster: sum(terrain.cost(...)), every cost a float.
            let mut costs = Vec::new();
            let mut prev = origin.clone();
            for p in &route {
                costs.push((self.cost(&prev, p, !truthy(&self.sheets[i]["card"]["crawler"]))?, false));
                prev = p.clone();
            }
            let route_distance = pysum(&costs);
            let order = plan.get("tumble_order").cloned().unwrap_or(json!([]));
            let names: Option<Vec<usize>> = order
                .as_array()
                .and_then(|o| o.iter().map(|n| n.as_str().and_then(|n| self.ids.iter().position(|x| x == n))).collect());
            let valid = names.as_ref().is_some_and(|v| (1..v.len()).all(|k| !v[..k].contains(&v[k])))
                && (tumble || !plan.contains_key("tumble_order"));
            if !valid {
                return reject("invalid Tumble tie order");
            }
            let accelerated = plan.get("accelerated_tumble") == Some(&json!(true));
            self.tumbling = Tumbling {
                priority: names.unwrap_or_default(),
                checked: Vec::new(),
                penalty: if accelerated { 10 } else { 0 },
                surface: Vec::new(),
            };
            // Passage replaces the ordinary avoidance roll against the same opponent.
            let mut provoked: Vec<usize> = passages.iter().map(|&(j, _, _)| j).collect();
            let (mut distance, mut budget) = (0.0f64, 0.0f64);
            let limit = if tumble {
                if accelerated { 1.0 } else { 0.5 }
            } else if withdraw || (charge && self.condition(i).as_deref() != Some("staggered")) {
                2.0
            } else {
                1.0 + stride.is_some() as i64 as f64
            };
            for (segment, (dest, &end)) in route.iter().zip(&points).enumerate() {
                if dest.as_array().is_some_and(|d| d.iter().any(Value::is_boolean)) {
                    return reject("expected finite [x,y,z]");
                }
                let start = self.pos(i);
                let sources = self.s["units"][i]["mods"].as_array().into_iter().flatten()
                    .filter(|m| m["stat"] == "frightened_source").filter_map(|m| m["value"].as_u64());
                for source in sources.map(|s| s as usize).filter(|&s| s != i && s < self.ids.len()) {
                    if self.present(source) && self.same_plane(i, source) {
                        let fear_at = self.pos(source);
                        let towards: f64 = (0..3).map(|k| (start[k] - fear_at[k]) * (end[k] - start[k])).sum();
                        if towards < -1e-9 {
                            return reject("frightened creature cannot move closer to its source");
                        }
                    }
                }
                let from = self.s["actors"][i]["position"].clone();
                let kinds_se = (kinds(&from), kinds(dest));
                let fly = end[2] != 0.0 || start[2] != 0.0;
                let speed = self.fogbound(&from, self.travel(i, fly));
                let feet = self.cost(&from, dest, !truthy(&self.sheets[i]["card"]["crawler"]))?;
                if speed == 0.0 && feet != 0.0 {
                    return reject("unavailable movement");
                }
                budget += feet / if speed == 0.0 { 1.0 } else { speed };
                distance += feet;
                if budget > limit + 1e-10 {
                    return reject("movement exceeds speed");
                }
                if tumble {
                    self.tumbling.surface = self.tumble_surface(&from, dest)?;
                }
                if feet != 0.0 && route_distance > 5.0 && !(withdraw && segment == 0) {
                    self.provoke_threats(i, start, &mut provoked, "move more than 5 feet", None, tumble)?;
                    if self.movement_interrupted(i, start) {
                        return Ok(true);
                    }
                }
                let entries: Vec<(usize, f64)> =
                    passages.iter().filter(|&&(_, n, _)| n == segment).map(|&(j, _, t)| (j, t)).collect();
                if feet != 0.0
                    && (route_distance > 5.0 || !entries.is_empty())
                    && self.crossed_threats(i, start, end, kinds_se, &mut provoked, tumble, &entries, route_distance > 5.0)?
                {
                    self.moved = true;
                    return Ok(true);
                }
                if self.s.get("timeline").is_some() && feet != 0.0 && self.ready_crossing(i, start, end, kinds_se)? {
                    return Ok(true);
                }
                self.s["actors"][i]["position"] = dest.clone();
                if self.enter_areas(i, &from, dest)? && self.movement_interrupted(i, end) {
                    self.moved = true;
                    return Ok(true);
                }
                if self.s.get("timeline").is_some() {
                    self.target = Some(i);
                    if !self.before_action(i, "move", "@move")? {
                        return Ok(true);
                    }
                }
            }
            if budget > limit + 1e-10 {
                return reject("movement exceeds speed");
            }
            stride_used_for_route = stride.is_some() && distance > 5.0;
            spent = (distance != 0.0 && (withdraw || tumble))
                || (distance > 5.0 && (stride.is_none() || budget > 1.0 + 1e-10));
            self.moved = spent;
            if charge {
                spent = false;
            } else if spent && !(withdraw || tumble) {
                let standard = self.standard(i);
                let main = plan.get("main").cloned().unwrap_or(json!("pass"));
                if !(main == "pass" || main == "auto" || standard.contains(&main)) {
                    return reject("action requires stationary turn");
                }
                spent = standard.is_empty();
            }
            self.event(json!({
                "actor": i, "origin": origin, "move": route.last(), "feet": distance,
                "spent_main": spent, "withdrawal": withdraw, "tumbled": tumble,
            }));
        }
        if let Some(name) = plan.get("retrieve") {
            // roster.Turn.prepare_action: pick a dropped item back up.
            let drops = self.drops(i);
            let reach = self.reach(i);
            let Some(spot) = name.as_str().and_then(|n| drops.get(n)).and_then(coords) else {
                return reject("item unavailable");
            };
            if dist(self.pos(i), spot) > reach {
                return reject("item unavailable");
            }
            if self.moved || plan.contains_key("form") {
                return reject("retrieval spends move");
            }
            let name = name.as_str().unwrap_or("").to_string();
            let limb = self.sheets[i]["card"]["forms"][name.as_str()].get("limb").cloned();
            if limb.is_some_and(|l| self.crippled(i, &l)) {
                return reject("impaired");
            }
            let at = self.pos(i);
            self.provoke_threats(i, at, &mut Vec::new(), "pick up an item", None, false)?;
            if !self.present(i) || self.disabled(i) || self.done() {
                self.event(json!({"actor": i, "cancelled": "pick up an item"}));
                return Ok(true);
            }
            if let Some(d) = self.s["dropped"].get_mut(self.ids[i].as_str()).and_then(Value::as_object_mut) {
                d.remove(&name);
            }
            if let Some(st) = self.s["units"][i]["statuses"].as_array_mut() {
                if let Some(p) = st.iter().position(|x| x == "disarmed") {
                    st.remove(p);
                }
            }
            self.change(i, &json!(name), "retrieved")?;
            if let (Some(source), false) = (&stride, stride_used_for_route) {
                self.event(json!({"actor": i, "extra_move": "retrieve", "source": source}));
            } else {
                self.moved = true;
                spent = self.standard(i).is_empty();
                let main = plan.get("main").cloned().unwrap_or(json!("pass"));
                if !(main == "pass" || main == "auto" || self.standard(i).contains(&main)) {
                    return reject("retrieval spends move");
                }
            }
        }
        // roster.prepare_action: leaving by the declared exit point ends the
        // turn and spends main.
        if plan.get("exit").is_some_and(truthy) {
            if ["target", "form", "swift", "main"].iter().any(|k| plan.contains_key(*k)) {
                return reject("exit ends this turn");
            }
            let goal = self.s["actors"][i].get("exit").and_then(coords);
            if goal.is_none() || goal != coords(&self.s["actors"][i]["position"]) {
                return reject("exit point not reached");
            }
            let id = json!(self.ids[i]);
            if let Some(e) = self.s["escaped"].as_array_mut() {
                e.push(id.clone());
            }
            self.event(json!({"escaped": id}));
            return Ok(true);
        }
        let enemies: Vec<usize> = self.enemies(i).into_iter().filter(|&j| self.sees(i, j)).collect();
        let j = if let Some(t) = plan.get("target") {
            match t.as_str().and_then(|t| self.ids.iter().position(|x| x == t)) {
                // A declared target may be unseen but pinpointed; it is never
                // chosen automatically.
                Some(k) if enemies.contains(&k) || (self.enemies(i).contains(&k) && self.pinpointed(i, k)) => k,
                _ => return reject("target unavailable"),
            }
        } else if let Some(&first) = enemies.first() {
            let mut best = (first, self.dist(i, first));
            for &k in &enemies[1..] {
                let d = self.dist(i, k);
                if d < best.1 {
                    best = (k, d);
                }
            }
            best.0
        } else {
            // roster.prepare_action: with no visible opponent the turn passes
            // unless main or swift names an action, which then targets the
            // actor itself (not ported).
            if plan.contains_key("target") {
                return reject("no visible opponent");
            }
            self.self_actions = ["main", "swift"].iter().any(|k| plan.get(*k).is_some_and(|v| v != "pass"));
            if !self.self_actions {
                return Ok(true);
            }
            i
        };
        self.bind(i, j);
        let distance = self.distance(i);
        // Across planes roster.Turn.distance is math.inf and the reference
        // logs it. JSON has no infinity, so the event carries INFINITE and
        // the reply writer (lib.rs) prints it as Python's json does.
        let logged = if distance.is_finite() { json!(distance) } else { json!(INFINITE) };
        self.event(json!({"actor": i, "target_id": self.ids[j], "distance": logged}));
        // A staggered creature that moved has spent its one action.
        if self.moved && self.condition(i).as_deref() == Some("staggered") {
            let main = plan.get("main").cloned().unwrap_or(json!("auto"));
            if !(main == "auto" || main == "pass") || self.declaration.is_some() {
                return reject("staggered: move already spent");
            }
            return Ok(true);
        }
        Ok(spent)
    }

    /// abilities.Turn.run's own-turn form transition: the declared form, or
    /// the form's automatic switch once hit points fall to its threshold;
    /// its equipment steps (roster.pay_transition_actions), then the change.
    /// Returns whether the main action is spent.
    fn transition(&mut self, plan: &Map<String, Value>, mut spent_main: bool) -> R<bool> {
        let i = self.i;
        let form = self.form(i).clone();
        let sheets = Rc::clone(&self.sheets);
        let forms = &sheets[i]["card"]["forms"];
        let crippled = self.nat(i, "crippled").clone();
        let lame = |name: &Value| {
            forms[name.as_str().unwrap_or("")].get("limb").is_some_and(|l| crippled.as_array().is_some_and(|c| c.contains(l)))
        };
        let declared = plan.contains_key("form");
        let mut desired = plan.get("form").cloned().or_else(|| form.get("auto").cloned()).unwrap_or(Value::Null);
        if !declared {
            let threshold = form.get("switch_hp").and_then(Value::as_i64).unwrap_or(self.ni(i, "max_hp"));
            if self.ni(i, "hp") > threshold || (!desired.is_null() && lame(&desired)) {
                desired = Value::Null;
            }
        }
        let truthy = match &desired {
            Value::Null | Value::Bool(false) => false,
            Value::String(s) => !s.is_empty(),
            _ => return unsupported("form declaration other than a name"),
        };
        if !truthy || desired == self.s["units"][i]["form"] {
            return Ok(spent_main);
        }
        if !form.get("choices").and_then(Value::as_array).is_some_and(|c| c.contains(&desired)) {
            return reject("illegal transition");
        }
        if lame(&desired) {
            return reject("form unavailable");
        }
        let grip = form.get("grips").and_then(Value::as_array).is_some_and(|g| g.contains(&desired));
        let unit = &self.s["units"][i];
        if grip && (unit.get("holding").is_some() || unit.get("held_by").is_some()) {
            return reject("hands unavailable for grip change");
        }
        let drop_item = match plan.get("drop_item") {
            None => false,
            Some(Value::Bool(b)) => *b,
            Some(_) => return reject("drop_item must be boolean"),
        };
        if drop_item && grip {
            return reject("cannot drop during a grip change");
        }
        // abilities.Turn.transition_actions.
        let target = forms[desired.as_str().unwrap_or("")].clone();
        let mut steps: Vec<Value> = Vec::new();
        if !grip {
            let (current_item, target_item) = (form.get("item").cloned(), target.get("item").cloned());
            if current_item != target_item {
                if drop_item {
                    if current_item.as_ref().map_or(true, |v| !crate::turn::truthy(v)) {
                        return reject("drop requires a held item");
                    }
                    steps.push(json!({
                        "operation": "drop", "item": current_item, "action": "free",
                        "item_source": form.get("item_source"),
                        "action_source": {"name": DROP_EVIDENCE.0, "sha256": DROP_EVIDENCE.1},
                    }));
                } else if let Some(action) = form.get("stow_action") {
                    steps.push(json!({
                        "operation": "stow", "item": current_item, "action": action,
                        "item_source": form.get("item_source"), "action_source": form.get("stow_source"),
                    }));
                }
                if let Some(action) = target.get("draw_action") {
                    let quick = if action == "move" { self.feat_receipt(i, "Quick Draw")? } else { None };
                    if let Some(quick) = quick {
                        self.event(json!({
                            "actor": i, "quick_draw": target_item, "source": quick,
                            "item_source": target.get("item_source"), "action_source": target.get("draw_source"),
                        }));
                    } else {
                        steps.push(json!({
                            "operation": "draw", "item": target_item, "action": action,
                            "item_source": target.get("item_source"), "action_source": target.get("draw_source"),
                        }));
                    }
                }
            }
            if form.get("switch_main") == Some(&json!(true)) {
                steps.push(json!({"operation": "transition", "item": target.get("item"), "action": "main"}));
            }
        }
        // roster.Turn.pay_transition_actions.
        let mut interrupted = false;
        for step in &steps {
            if step["operation"] == "drop" {
                let (id, form) = (self.ids[i].clone(), self.s["units"][i]["form"].as_str().unwrap_or("").to_string());
                let at = self.s["actors"][i]["position"].clone();
                let dropped = self.s.as_object_mut().expect("state").entry("dropped").or_insert_with(|| json!({}));
                dropped.as_object_mut().expect("dropped").entry(id).or_insert_with(|| json!({}))[form.as_str()] = at;
                continue;
            }
            if step["operation"] == "stow" {
                let at = self.pos(i);
                self.provoke_threats(i, at, &mut Vec::new(), "sheathe a weapon", None, false)?;
                if !self.present(i) || self.disabled(i) || self.done() {
                    self.event(json!({"actor": i, "cancelled": "sheathe a weapon"}));
                    interrupted = true;
                    spent_main = true;
                    break;
                }
            }
            let staggered = self.condition(i).as_deref() == Some("staggered");
            let paid = self.op(
                "pay_action",
                json!({"action": step["action"], "staggered": staggered, "moved": self.moved, "spent_main": spent_main}),
            )?;
            self.moved = paid[0].as_bool().unwrap_or(self.moved);
            spent_main = paid[1].as_bool().unwrap_or(spent_main);
        }
        if interrupted {
            return Ok(spent_main);
        }
        if !steps.is_empty() {
            self.event(json!({"actor": i, "equipment_transition": desired, "actions": steps}));
        }
        if spent_main {
            let main = plan.get("main").cloned().unwrap_or(json!("auto"));
            if !(main == "pass" || main == "auto") {
                return reject("transition spends main");
            }
        }
        // roster.Turn.change: flight lost in the air needs a landing the
        // kernel does not resolve.
        self.change(i, &desired, "own turn")?;
        Ok(spent_main)
    }

    /// roster.Turn.movement_interrupted.
    fn movement_interrupted(&mut self, mover: usize, at: P) -> bool {
        !self.present(mover) || self.disabled(mover) || self.done() || self.pos(mover) != at
    }

    /// roster.Turn.provoke_threats: one opportunity per threatening enemy.
    /// No creature in the slice has an opportunity-attack rule, so every
    /// threatening enemy is examined and none attacks; the damage list stays
    /// empty. A provoking action outside the verified table is unsupported.
    fn provoke_threats(
        &mut self,
        mover: usize,
        origin: P,
        provoked: &mut Vec<usize>,
        reason: &str,
        candidates: Option<usize>,
        tumble: bool,
    ) -> R<Vec<i64>> {
        self.provoke_threats_as(mover, origin, provoked, reason, candidates, tumble, false)
    }

    /// provoke_threats with roster's `conditional` argument: a conditional
    /// action (roster.Turn.provoke_action for a rule with an
    /// opportunity_exemption) may also name a "varies" row of the table.
    #[allow(clippy::too_many_arguments)]
    fn provoke_threats_as(
        &mut self,
        mover: usize,
        origin: P,
        provoked: &mut Vec<usize>,
        reason: &str,
        candidates: Option<usize>,
        tumble: bool,
        conditional: bool,
    ) -> R<Vec<i64>> {
        // roster.provoke_threats: a failed occupied Tumble provokes as a
        // table row that does.
        if reason == TABLE_NOTE {
            // skill_check.ACTIONS_TABLE["_source"] is the table's citation,
            // a string and no row: the reference stops with a TypeError.
            return unsupported("provoking action without a table row");
        }
        if !(reason == PASSAGE || PROVOKING.contains(&reason) || conditional && PROVOKING_VARIES.contains(&reason)) {
            // The reference refuses the turn: require(..., "unverified
            // provoking action") (abilities.validate keeps such a rule off
            // a compiled sheet, so only a hand-built state names one).
            return reject("unverified provoking action");
        }
        let mut damage = Vec::new();
        let mut enemies = self.enemies(mover);
        if tumble {
            let rank = |j: usize, p: &Vec<usize>| p.iter().position(|&x| x == j).unwrap_or(p.len());
            let p = self.tumbling.priority.clone();
            enemies.sort_by_key(|&j| rank(j, &p));
        }
        for attacker in enemies {
            if candidates.is_some_and(|c| c != attacker) || provoked.contains(&attacker) || !self.present(attacker) {
                continue;
            }
            if dist(self.pos(attacker), origin) > self.reach(attacker) + 1e-9 {
                continue;
            }
            // roster.Turn.opportunity_rule: a single named melee rule (a rule
            // by form is refused when the state is read).
            let Some(rule) = self.opportunity_rule(attacker) else {
                continue;
            };
            if !self.sees(attacker, mover) {
                continue;
            }
            let source = self.s["units"][attacker].get("opportunity_source").cloned().unwrap_or(Value::Null);
            if self.s["units"][attacker].get("flat_footed") == Some(&json!(true)) && source.is_null() {
                continue;
            }
            let left = self.s["units"][attacker]["opportunity_left"].as_i64().unwrap_or(0);
            if left == 0 || self.disabled(attacker) {
                continue;
            }
            let spec_sheets = Rc::clone(&self.sheets);
            let spec = &spec_sheets[attacker]["rules"][rule.as_str()];
            if spec.get("forms").and_then(Value::as_array).is_some_and(|f| !f.contains(&self.s["units"][attacker]["form"])) {
                continue;
            }
            if spec.get("provokes") == Some(&json!("attack (unarmed)"))
                && self.feat_receipt(attacker, "Improved Unarmed Strike")?.is_none()
            {
                continue;
            }
            let attack = self.rule(attacker, &rule)["effects"][0].clone();
            if let Some(blocker) = self.power_blocker(attacker, std::slice::from_ref(&attack)) {
                self.event(json!({"actor": attacker, "target": mover, "opportunity_skipped": rule, "reason": blocker}));
                continue;
            }
            provoked.push(attacker);
            if tumble && self.tumble_roll(mover, attacker, &self.s["actors"][mover]["position"].clone(), 15)? {
                continue;
            }
            self.s["units"][attacker]["opportunity_left"] = json!(left - 1);
            let prior = self.target;
            let partners = self.partner.clone();
            let (hp, nonlethal) = (self.ni(mover, "hp"), self.ni(mover, "nonlethal"));
            let soaked = self.soaked[mover];
            self.bind(attacker, mover);
            self.event(json!({
                "actor": attacker,
                "opportunity_attack": rule,
                "provoked_by": self.ids[mover],
                "provoked_by_action": reason,
                // The provoking square: the caster's own, the square a move
                // leaves, or the point where a segment exits reach.
                "origin": self.s["actors"][mover]["position"],
                "action_source": if reason == PASSAGE { TUMBLE_SOURCE } else { ACTION_SOURCE },
                "remaining": left - 1,
                "source": source,
            }));
            // The strike itself, as the attacker's ordinary melee profile: no
            // {effect: profile} record follows, as in the reference.
            let struck = self.profile(attacker, &attack, true);
            self.target = prior;
            self.restore_partners(partners);
            struck?;
            // TEMP_HP: damage the mover's temporary hit points took is dealt.
            let taken = hp - self.ni(mover, "hp") + self.ni(mover, "nonlethal") - nonlethal
                + self.soaked[mover] - soaked;
            if taken > 0 {
                damage.push(taken);
            }
            if !self.present(mover) || self.disabled(mover) || self.done() {
                return Ok(damage);
            }
        }
        Ok(damage)
    }

    /// roster.Turn.crossed_threats: occupied-space entries (`entries`, a
    /// DC 25 Tumble each) and, for an `ordinary` move, reach exits.
    #[allow(clippy::too_many_arguments)]
    fn crossed_threats(
        &mut self,
        mover: usize,
        start: P,
        end: P,
        (ks, ke): ([bool; 3], [bool; 3]),
        provoked: &mut Vec<usize>,
        tumble: bool,
        entries: &[(usize, f64)],
        ordinary: bool,
    ) -> R<bool> {
        let from = self.s["actors"][mover]["position"].clone();
        let mut times: Vec<(usize, f64)> = entries.to_vec();
        for enemy in self.enemies(mover) {
            if !ordinary || provoked.contains(&enemy) {
                continue;
            }
            if let Some(f) = crossed_reach_exit(start, end, self.pos(enemy), self.reach(enemy), ks, ke) {
                match times.iter_mut().find(|(k, _)| *k == enemy) {
                    Some(t) => t.1 = f,
                    None => times.push((enemy, f)),
                }
            }
        }
        let mut order = self.enemies(mover);
        let time = |j: usize| times.iter().find(|(k, _)| *k == j).map_or(2.0, |(_, f)| *f);
        let priority = if tumble { self.tumbling.priority.clone() } else { Vec::new() };
        let rank = |j: usize| priority.iter().position(|&x| x == j).unwrap_or(priority.len());
        order.sort_by(|a, b| {
            time(*a)
                .partial_cmp(&time(*b))
                .unwrap_or(std::cmp::Ordering::Equal)
                .then(rank(*a).cmp(&rank(*b)))
        });
        for enemy in order {
            let Some(&(_, fraction)) = times.iter().find(|(k, _)| *k == enemy) else {
                continue;
            };
            if !self.present(enemy) {
                continue;
            }
            let point = lerp(start, end, fraction);
            let at = coords(&point).unwrap_or(start);
            self.s["actors"][mover]["position"] = point.clone();
            if tumble {
                self.tumbling.surface = self.tumble_surface(&from, &point)?;
            }
            if entries.iter().any(|(k, _)| *k == enemy) {
                if self.tumble_roll(mover, enemy, &point, 25)? {
                    continue;
                }
                self.event(json!({"actor": mover, "passage_stopped": self.ids[enemy], "position": point}));
                self.provoke_threats(mover, at, &mut Vec::new(), PASSAGE, Some(enemy), false)?;
                return Ok(true);
            }
            self.provoke_threats(mover, at, provoked, "move more than 5 feet", Some(enemy), tumble)?;
            if self.movement_interrupted(mover, at) {
                return Ok(true);
            }
        }
        Ok(false)
    }

    /// roster.Turn.occupied_passages: (enemy, segment, entry fraction) for
    /// each enemy whose occupied space the route passes through.
    fn occupied_passages(&self, mover: usize, origin: &Value, route: &[Value], tumble: bool) -> R<Vec<(usize, usize, f64)>> {
        let mut passages: Vec<(usize, usize, f64)> = Vec::new();
        for enemy in self.enemies(mover) {
            let Some(half) = self.s["actors"][enemy].get("occupied_half").and_then(coords) else {
                continue;
            };
            let centre = self.pos(enemy);
            let low = [centre[0] - half[0], centre[1] - half[1], centre[2] - half[2]];
            let high = [centre[0] + half[0], centre[1] + half[1], centre[2] + half[2]];
            let inside = |p: P| (0..3).all(|c| (p[c] - centre[c]).abs() < half[c]);
            let at = |v: &Value| coords(v).unwrap_or_default();
            if inside(at(origin)) {
                return reject("movement starts inside enemy space");
            }
            if route.last().is_some_and(|p| inside(at(p))) {
                return reject("cannot end inside enemy space");
            }
            let mut start = at(origin);
            for (n, dest) in route.iter().enumerate() {
                let end = at(dest);
                let from = start;
                start = end;
                let Some((lo, hi)) = interval(from, end, low, high, None, [false; 3], [false; 3]) else {
                    continue;
                };
                if lo == hi {
                    continue;
                }
                let mid = pysum(&[(lo, false), (hi, false)]) / 2.0;
                if !inside([0, 1, 2].map(|c| from[c] + mid * (end[c] - from[c]))) {
                    continue;
                }
                if !tumble {
                    return reject("occupied enemy passage requires Tumble");
                }
                if passages.iter().any(|&(j, _, _)| j == enemy) {
                    if !inside(from) {
                        return reject("repeated occupied entry needs separate movement");
                    }
                    continue;
                }
                passages.push((enemy, n, lo));
            }
        }
        Ok(passages)
    }

    /// roster.Turn.ready_crossing: fire a movement Ready where the mover
    /// first comes within its range. True when the movement is interrupted.
    fn ready_crossing(&mut self, i: usize, start: P, end: P, (ks, ke): ([bool; 3], [bool; 3])) -> R<bool> {
        let mut fired: Vec<String> = Vec::new();
        loop {
            let mut best: Option<(f64, String)> = None;
            let held = self.s["held"].as_object().cloned().unwrap_or_default();
            for (key, h) in &held {
                if h["against"] != json!(self.ids[i]) || h["when"] != "@move" || fired.contains(key) {
                    continue;
                }
                let Some(j) = self.ids.iter().position(|x| x == key) else {
                    continue;
                };
                if !self.present(j) {
                    continue;
                }
                let within = h.get("within").and_then(Value::as_f64);
                if let Some(t) = range_entry(start, end, self.pos(j), within, ks, ke, kinds(&self.s["actors"][j]["position"])) {
                    if t < 1.0 && best.as_ref().map_or(true, |(b, _)| t < *b) {
                        best = Some((t, key.clone()));
                    }
                }
            }
            let Some((t, key)) = best else {
                return Ok(false);
            };
            fired.push(key);
            self.s["actors"][i]["position"] = lerp(start, end, t);
            self.target = Some(i);
            if !self.before_action(i, "move", "@move")? {
                return Ok(true);
            }
        }
    }

    /// roster.Turn.before_action: provoked opportunities, then any Ready held
    /// against this action, each followed by Concentration for the damage it
    /// dealt. False cancels the action.
    fn before_action(&mut self, i: usize, w: &str, name: &str) -> R<bool> {
        let acting = i == self.i && matches!(w, "main" | "swift" | "move");
        if acting {
            // `if reason:` in the reference: an empty name provokes nothing.
            let mut reason = self
                .rule(i, name)
                .get("provokes")
                .and_then(Value::as_str)
                .filter(|reason| !reason.is_empty())
                .map(String::from);
            let exemption = self.rule(i, name).get("opportunity_exemption").and_then(Value::as_str).map(String::from);
            if let (Some(action), Some(feat)) = (reason.clone(), exemption.as_deref()) {
                if let Some(source) = self.feat_receipt(i, &feat.to_lowercase())? {
                    self.event(json!({"actor": i, "opportunity_exemption": feat, "action": action, "source": source}));
                    reason = None;
                }
            }
            if let Some(reason) = reason {
                // roster.Turn.provoke_action(i, reason, bool(exemption)).
                let at = self.pos(i);
                let damage =
                    self.provoke_threats_as(i, at, &mut Vec::new(), &reason, None, false, exemption.is_some())?;
                let active = self.present(i) && !self.disabled(i) && !self.done();
                if !active {
                    self.event(json!({"cancelled": name, "actor": i, "reason": "opportunity"}));
                    return Ok(false);
                }
                for amount in damage {
                    if !self.concentration_check(i, name, amount)? {
                        return Ok(false);
                    }
                }
            }
        }
        if self.s.get("timeline").is_none() || !acting {
            return Ok(true);
        }
        let original = self.target;
        let mut hp = self.ni(i, "hp");
        let mut soaked = self.soaked[i];
        let keys: Vec<String> = self.s["timeline"]["order"]
            .as_array()
            .map(|o| o.iter().filter_map(|k| k.as_str().map(String::from)).collect())
            .unwrap_or_default();
        for key in keys {
            let Some(held) = self.s["held"].get(&key).cloned() else {
                continue;
            };
            if held["against"] != json!(self.ids[i]) || held["when"] != json!(name) {
                continue;
            }
            let Some(j) = self.ids.iter().position(|x| *x == key) else {
                continue;
            };
            if !self.present(j) || self.disabled(j) || !self.sees(j, i) {
                continue;
            }
            let within = held.get("within").and_then(Value::as_f64).unwrap_or(f64::INFINITY);
            if self.dist(j, i) > within + 1e-9 {
                continue;
            }
            self.bind(i, j);
            // roster.before_action: the readied action resolves in a manual
            // window with no recovery lock; both are restored afterwards.
            let saved = (
                std::mem::replace(&mut self.window, Map::from_iter([("manual".to_string(), json!(true))])),
                std::mem::replace(&mut self.lock, false),
                std::mem::replace(&mut self.pending_recovery, false),
            );
            let action = held["action"].as_str().unwrap_or("").to_string();
            let fired = match self.eligible(j, &action, true)? {
                Some(_) => false,
                None => {
                    let interrupt = self.clock(json!({"op": "interrupt", "actor": key, "event": name}))?;
                    self.event(json!({ "interrupt": interrupt }));
                    if let Some(h) = self.s["held"].as_object_mut() {
                        h.remove(&key);
                    }
                    self.fire(j, "main", Some(json!(action)))?;
                    true
                }
            };
            (self.window, self.lock, self.pending_recovery) = saved;
            self.rebind(i, original);
            if !fired {
                continue;
            }
            let gone = original.map_or(true, |o| !self.present(o));
            if self.done() || !self.present(i) || self.disabled(i) || gone {
                self.event(json!({"cancelled": name, "actor": i}));
                return Ok(false);
            }
            let damage = hp - self.ni(i, "hp") + self.soaked[i] - soaked;
            hp = self.ni(i, "hp");
            soaked = self.soaked[i];
            if damage > 0 && !self.concentration_check(i, name, damage)? {
                return Ok(false);
            }
            if w == "move" {
                if immobile(&self.s["units"][i]) || self.s["units"][i].get("prone") == Some(&json!(true)) {
                    return Ok(false);
                }
                continue;
            }
            if self.eligible(i, name, true)?.is_some() {
                self.event(json!({"cancelled": name, "actor": i}));
                return Ok(false);
            }
        }
        Ok(true)
    }

    fn rebind(&mut self, i: usize, original: Option<usize>) {
        match original {
            Some(o) => self.bind(i, o),
            None => self.target = None,
        }
    }

    /// roster.Turn.concentration_check: DC 10 + damage + spell level. A
    /// failed check loses the spell and its cost.
    fn concentration_check(&mut self, i: usize, name: &str, damage: i64) -> R<bool> {
        let spell = self.s["actors"][i].get("spells").and_then(|s| s.get(name)).cloned();
        let Some(spell) = spell else {
            return Ok(true);
        };
        let dc = 10 + damage + spell["level"].as_i64().unwrap_or(0);
        let skill_mod = self.skill_mod(i, "concentration");
        let total = self.die(20)? + spell["concentration"].as_i64().unwrap_or(0) + skill_mod;
        let mut e = json!({"actor": i, "concentration": total, "dc": dc, "interrupted": name});
        if skill_mod != 0 {
            e["skill_mod"] = json!(skill_mod);
        }
        self.event(e);
        if total >= dc {
            return Ok(true);
        }
        for (pool, n) in self.costs(i, name) {
            let left = self.left(i, &pool);
            self.set_left(i, &pool, json!(left - n));
        }
        self.event(json!({"actor": i, "cancelled": name, "reason": "concentration"}));
        Ok(false)
    }

    /// Why `name` cannot be used now, or None: roster.Turn.eligible then
    /// abilities.Turn.eligible, with the checks that can fire inside the
    /// slice, in the reference order. `manual` is the window's manual flag
    /// (an explicitly chosen or readied action).
    /// abilities.Turn.selected_purge_group.
    fn selected_purge_group(&self, k: usize, name: &str) -> Option<String> {
        self.purge_selection.as_ref().filter(|(i, n, _)| *i == k && n == name).map(|(_, _, g)| g.clone())
    }

    fn eligible(&mut self, k: usize, name: &str, manual: bool) -> R<Option<String>> {
        let no = |why: &str| Ok(Some(why.to_string()));
        let j = match self.other(k) {
            Some(j) if self.present(k) && self.present(j) => j,
            _ => return no("no perceived target"),
        };
        if k != j && !(self.sees(k, j) || self.pinpointed(k, j)) {
            return no("no perceived target");
        }
        let set = |v: Option<&Value>| v.is_some_and(|v| !matches!(v, Value::Null | Value::Bool(false)));
        if set(self.rule(k, name).get("needs_sight")) && k != j && !self.sees(k, j) {
            return no("requires sight of the target");
        }
        // roster.eligible: an invisible actor told to preserve its
        // concealment withholds actions that would end it, unless the action
        // was chosen explicitly (`manual`: abilities.Turn.fire sets the
        // window's manual flag while it checks a chosen window).
        let preserving = self.s.get("preserve_concealment").and_then(Value::as_array).is_some_and(|l| l.contains(&json!(self.ids[k])));
        if preserving
            && !manual
            && self.s["units"][k]["mods"].as_array().is_some_and(|m| m.iter().any(|m| m["stat"] == "invisible" && m["group"] == "invisibility"))
            && self.breaks_concealment(k, name)
        {
            return no("preserving concealment");
        }
        // roster.eligible: a spoken command needs a living listener sharing
        // a language, outside silent terrain.
        if self.rule(k, name).get("spoken_command").is_some_and(|v| !matches!(v, Value::Null | Value::Bool(false))) {
            let speaks = |a: &Value| a["languages"].as_array().cloned().unwrap_or_default();
            let mine = speaks(&self.s["actors"][k]);
            let theirs = speaks(&self.s["actors"][j]);
            if self.s["actors"][j].get("living") != Some(&json!(true))
                || !mine.iter().any(|l| theirs.contains(l))
                || self.tagged(&self.s["actors"][j]["position"], "silent")
            {
                return no("requires living listener and shared audible language");
            }
        }
        let disarms = self.rule(k, name)["effects"].as_array().is_some_and(|l| l.iter().any(|e| e["op"] == json!("disarm")));
        if disarms && !self.disarm_available(k, j) {
            return no("disarm requires two equipped melee weapons in reach");
        }
        // roster.Turn.eligible: a cure on oneself needs a living caster.
        if self.rule(k, name).get("living_self") == Some(&json!(true)) && self.s["actors"][k].get("living") != Some(&json!(true)) {
            return no("requires a living caster");
        }
        // roster.Turn.eligible: a sustained spell is cast within its range.
        let sustained = self.s["actors"][k].get("sustain").and_then(|x| x.get(name)).map(|x| x["range"].as_f64().unwrap_or(0.0));
        if sustained.is_some_and(|range| self.distance(k) > range) {
            return no("sustain range");
        }
        if set(self.rule(k, name).get("verbal")) && self.tagged(&self.s["actors"][k]["position"], "silent") {
            return no("verbal component suppressed");
        }
        // requires_ground: the rule's tag on the ground the actor stands on.
        if let Some(tag) = self.s["actors"][k].get("requires_ground").and_then(|g| g.get(name)).filter(|t| truthy(t)) {
            let at = &self.s["actors"][k]["position"];
            if self.pos(k)[2] != 0.0 || !self.tagged(at, tag.as_str().unwrap_or("")) {
                return no("terrain");
            }
        }
        let rule_sheets = Rc::clone(&self.sheets);
        let rule = &rule_sheets[k]["rules"][name];
        let hostile = rule["effects"].as_array().map_or(&[][..], Vec::as_slice).iter()
            .any(|e| e["target"] == "other" || matches!(e["op"].as_str(), Some("profile" | "guard")));
        // roster.eligible: an action on oneself must be harmless, unfielded,
        // in an ordinary window, and declared with no opponent in sight.
        if k == j {
            let fielded = self.s["actors"][k].get("fields").and_then(|f| f.get(name)).and_then(|f| f.get("target")).is_some_and(truthy);
            let ordinary = matches!(rule["time"].as_str(), Some("swift" | "main" | "start" | "end"));
            if hostile || sustained.is_some() || fielded || !ordinary || !self.self_actions {
                return no("requires opponent");
            }
        }
        let (at, there) = (self.s["actors"][k]["position"].clone(), self.s["actors"][j]["position"].clone());
        if hostile && !self.clear(&at, &there, &["barrier"]) {
            return no("barrier");
        }
        let window = rule["time"].as_str().unwrap_or("").to_string();
        let charging = self.charge_attack.as_deref() == Some(name);
        if self.moved && k == self.i && window == "main" && !charging && !self.standard(k).contains(&json!(name)) {
            return no("movement restriction");
        }
        if self.dream_rounds(k, j) >= 3 && rule["effects"].as_array().is_some_and(|l| l.iter().any(|e| e["op"] == "dream_call")) {
            return no("dream limit");
        }
        if k == self.i
            && window == "main"
            && !charging
            && (self.moved || !self.standard(k).contains(&json!(name)))
            && self.condition(k).as_deref() == Some("staggered")
        {
            return no("staggered: one move or standard action");
        }
        if self.moved && k == self.i && rule.get("lock_prepared").is_some_and(|v| v != &json!(false) && !v.is_null()) {
            return no("moved before recovery");
        }
        let distance = self.distance(k);
        let limit = self.s["actors"][k].get("ranges").and_then(|r| r.get(name)).and_then(Value::as_f64);
        if limit.is_some_and(|l| distance > l) {
            return no("ability range");
        }
        let effects: &[Value] = rule["effects"].as_array().map_or(&[], Vec::as_slice);
        for e in effects {
            // roster.eligible checks a cone first, per effect; positions
            // compare as Python lists (5 == 5.0).
            if e.get("cone").is_some_and(truthy) {
                let (a, b) = (&self.s["actors"][j]["position"], &self.s["actors"][k]["position"]);
                let same = match (coords(a), coords(b)) {
                    (Some(p), Some(q)) => p == q,
                    _ => a == b,
                };
                if same {
                    return no("cone requires a nonzero direction");
                }
            }
            if e.get("line").is_some_and(truthy) {
                let (a, b) = (&self.s["actors"][j]["position"], &self.s["actors"][k]["position"]);
                let same = match (coords(a), coords(b)) {
                    (Some(p), Some(q)) => p == q,
                    _ => a == b,
                };
                if same {
                    return no("line requires a nonzero direction");
                }
            }
            let max_range = e.get("max_range").and_then(Value::as_f64);
            match e["op"].as_str() {
                Some("energy" | "area" | "test" | "native_check" | "quick_contest")
                    if e.get("max_range").is_some()
                        && (max_range.is_some_and(|m| distance > m) || !self.clear(&at, &there, &["solid", "barrier"])) =>
                {
                    return no("spell range or blocked path");
                }
                Some("profile") if distance > max_range.or(limit).unwrap_or(self.reach(k)) => {
                    return no("profile range")
                }
                Some("guard") if distance > self.reach(k) => return no("guard range"),
                _ => {}
            }
        }
        // abilities.Turn.eligible, in the reference order.
        let swung = self.sheets[k]["rules"][name]["uses_weapon"].clone();
        if self.s["units"][k]["wrecked"].as_array()
            .is_some_and(|l| l.contains(&json!(name)) || (!swung.is_null() && l.contains(&swung)))
        {
            // POWER_FIELD: a parry with a power weapon destroyed it.
            return no("weapon destroyed");
        }
        if truthy(&self.rule(k, name)["full_round"]) && self.mod_sum(k, "pinned") > 0 {
            // abilities PINNED: half actions only.
            return no("pinned: half actions only");
        }
        if truthy(&self.rule(k, name)["full_round"]) && self.mod_sum(k, "half_actions") > 0 {
            // abilities 40K CRITICAL DAMAGE: "may only take Half Actions".
            return no("critical injury: half actions only");
        }
        if truthy(&self.rule(k, name)["full_round"]) && truthy(&self.s["units"][k]["phased"]) {
            // abilities PHASE: turning solid spent a Half Action.
            return no("phasing: half actions only");
        }
        if truthy(&self.sheets[k]["card"]["incorporeal"]) {
            if let Some(t) = self.other(k) {
                if effects.iter().any(|x| x["op"] == json!("profile")
                    && self.passes_through(k, t, x) == Some("insubstantial attacker"))
                {
                    return no("insubstantial: cannot harm the solid");
                }
            }
        }
        if self.mod_sum(k, "blinded") > 0
            && effects.iter().any(|x| x["op"] == json!("profile") && truthy(&x["ranged"])) {
            // abilities 40K CRITICAL DAMAGE: Blind fails all BS Tests.
            return no("blinded: no ranged attacks");
        }
        if self.mod_sum(k, "weapon_dropped") > 0
            && effects.iter().any(|x| x["requires_limb"] == json!("Arm/Weapon Hand")) {
            return no("weapon dropped");
        }
        let flag = |key: &str| rule.get(key).is_some_and(|v| !matches!(v, Value::Null | Value::Bool(false)));
        let wflag = |t: &Turn, key: &str| t.window.get(key).is_some_and(|v| !matches!(v, Value::Null | Value::Bool(false)));
        let crippled = self.nat(k, "crippled").clone();
        let lame = |limb: &str| crippled.as_array().is_some_and(|c| c.contains(&json!(limb)));
        if let Some(blocker) = self.power_blocker(k, effects) {
            return Ok(Some(blocker));
        }
        if window == "targeted" && !wflag(self, "reflect_tag") {
            return no("no qualifying targeted effect");
        }
        if flag("deflect") {
            let free_hand = self.form(k).get("free_hand").cloned()
                .or_else(|| self.sheets[k]["card"].get("free_hand").cloned())
                .is_some_and(|v| v == json!(true));
            if !(wflag(self, "deflectable") && wflag(self, "ranged") && free_hand
                && self.s["units"][k].get("holding").is_none() && self.s["units"][k].get("held_by").is_none() && !lame("Arm/Weapon Hand"))
            {
                return no("requires ordinary projectile, awareness and free hand");
            }
        }
        if flag("stance_change") && !(self.adaptive[k] || manual) {
            return no("fixed stance policy");
        }
        if flag("stance_change") && self.lock {
            return no("recovery lock");
        }
        if flag("holding") && self.s["units"][k].get("holding").map(|h| h["target"].clone()) != Some(json!(j)) {
            return no("holding target");
        }
        if flag("held") && !self.escapable(k) {
            return no("not held");
        }
        if flag("requires_free") && (grappled(&self.s["units"][k]) || self.s["units"][k].get("holding").is_some()) {
            return no("grapple restriction");
        }
        if flag("stride") && !self.paying_stride {
            return no("movement declaration required");
        }
        if flag("ranged_trigger") && !wflag(self, "ranged") {
            return no("not ranged");
        }
        if flag("melee_trigger") && (!wflag(self, "melee_contact") || (rule["melee_trigger"] == json!(true) && distance > 5.0)) {
            return no("no eligible melee attack");
        }
        if flag("weapon_counter") {
            if wflag(self, "loses_dodge") {
                return no("Dexterity to AC denied");
            }
            let disarmed = self.s["units"][k]["statuses"].as_array().is_some_and(|s| s.contains(&json!("disarmed")));
            if disarmed || lame("Arm/Weapon Hand") {
                return no("melee weapon unavailable");
            }
        }
        let has_op = |op: &str| effects.iter().any(|e| e["op"] == json!(op));
        if wflag(self, "loses_dodge") && has_op("dodge_ac") {
            return no("dodge bonus unavailable");
        }
        if flag("will_only") && self.window.get("save_type") != Some(&json!("will")) {
            return no("not Will");
        }
        if rule.get("save_only").is_some() && self.window.get("save_type") != rule.get("save_only") {
            return no("wrong save type");
        }
        // The unit is read in place (copying it costs more than the check).
        let active = |t: &Turn, g: &Value| t.s["units"][k]["mods"].as_array().is_some_and(|ms| ms.iter().any(|m| &m["group"] == g));
        let selected = self.selected_purge_group(k, name).map(|g| vec![json!(g)]);
        if effects.iter().any(|e| {
            let groups = selected.as_deref().or_else(|| e["groups"].as_array().map(Vec::as_slice)).unwrap_or(&[]);
            e["op"] == json!("purge") && !groups.iter().any(|g| active(self, g))
        }) {
            return no("no qualifying condition");
        }
        if self.unconscious(k) {
            return no("unconscious from nonlethal damage");
        }
        let excused = matches!(window.as_str(), "save" | "pre_save") && flag("free");
        if (self.disabled(k) && !excused) || self.done() {
            return no(if self.nb(k, "incapacitated") {
                "critical turn suppression"
            } else if self.mod_sum(k, "skip") != 0 || self.mod_sum(k, "dazed") != 0 || self.mod_sum(k, "ffg_stunned") > 0 {
                "turn suppressed by active effect"
            } else {
                "encounter ended"
            });
        }
        if effects.iter().any(|e| e.get("from_pool").and_then(Value::as_str).is_some_and(|p| self.left(k, p) == 0)) {
            return no("empty effect pool");
        }
        if effects.iter().any(|e| e["fate_recovery"] == json!(true)) {
            if self.fate_left(k) <= 0 {
                return no("no Fate point available");
            }
            if !is_int(&self.sheets[k]["card"]["attributes"]["con"]) {
                return no("missing Constitution for Fate recovery");
            }
        }
        if effects.iter().any(|e| e.get("max_range").and_then(Value::as_f64).is_some_and(|m| distance > m)) {
            return no("range");
        }
        if let Some(forms) = rule.get("forms").and_then(Value::as_array) {
            if !forms.contains(&self.s["units"][k]["form"]) {
                return no("wrong form");
            }
        }
        if rule.get("unless_effect").is_some_and(|g| !g.is_null() && active(self, g)) {
            return no("effect already active");
        }
        let reaction = matches!(window.as_str(), "before" | "hurt" | "miss" | "save" | "pre_save" | "targeted");
        if reaction && self.mod_sum(k, "silence_reactions") != 0 && !flag("free") {
            return no("reactions silenced");
        }
        let has_status = |t: &Turn, x: &Value| t.s["units"][k]["statuses"].as_array().is_some_and(|l| l.contains(x));
        if rule.get("needs_status").is_some_and(|x| !has_status(self, x))
            || rule.get("blocked_status").is_some_and(|x| has_status(self, x))
        {
            return no("status");
        }
        if let Some(o) = rule.get("opening") {
            let status = o["status"].clone();
            let after = o["after_rounds"].as_i64().unwrap_or(0);
            let observed = self.s["units"][k].get("observed").and_then(Value::as_array).is_some_and(|l| l.contains(&json!(name)));
            let protected = self.form(j).get("protected").and_then(Value::as_array).is_some_and(|p| p.contains(&status));
            let has = self.s["units"][j]["statuses"].as_array().is_some_and(|l| l.contains(&status));
            if self.round - 1 < after || observed || protected || has || self.disabled(j) {
                return no("opening unavailable");
            }
        }
        if effects.iter().any(|e| e.get("requires_limb").and_then(Value::as_str).is_some_and(|l| lame(l))) {
            return no("impaired limb");
        }
        // abilities.availability_blocker: spent, cooling down, short of a
        // pool, or (lock_prepared) short of the card's reactions.
        let costs = self.costs(k, name);
        // A recharge-on-roll ability waiting for its roll counts as spent.
        let spent = self.s["units"][k]["spent"].as_array().is_some_and(|s| s.contains(&json!(name)))
            || self.s["units"][k].get("recharging").and_then(Value::as_array).is_some_and(|s| s.contains(&json!(name)));
        let cooldown = self.s["units"][k]["cool"].get(name).and_then(Value::as_i64).unwrap_or(0);
        let required = if flag("lock_prepared") {
            self.sheets[k]["card"].get("reactions").cloned().unwrap_or(json!(1))
        } else {
            Value::Null
        };
        if spent || cooldown != 0 || !costs.is_empty() || !required.is_null() {
            let pools: Vec<Value> = costs.iter().map(|(p, n)| json!([self.left(k, p), n])).collect();
            let blocker = self.op(
                "ability_availability",
                json!({"spent": spent, "cooldown_until": cooldown, "turns": self.s["units"][k]["turns"],
                       "pools": pools, "reactions": self.s["units"][k]["reactions"], "required_reactions": required}),
            )?;
            if let Some(b) = blocker.as_str() {
                return no(b);
            }
        }
        if let Some(effect) = rule.get("requires_effect").filter(|g| !g.is_null()) {
            let dreaming = effect == &json!("dream") && self.dream(k)["active"] == json!(true);
            if !dreaming && !active(self, effect) {
                return no("required effect absent");
            }
        }
        if self.lock && k == self.i && (flag("prepared") || reaction) {
            return no("recovery lock");
        }
        let haste = |g: &Value| g.as_str().is_some_and(|g| g.starts_with("haste."));
        if effects.iter().any(|e| e.get("group").is_some_and(haste)) && self.s["units"][k]["mods"].as_array().is_some_and(|ms| ms.iter().any(|m| haste(&m["group"]))) {
            return no("haste active");
        }
        if window == "before" && wflag(self, "ranged") && has_op("guard") {
            return no("ranged guard restriction");
        }
        if flag("manual") && !manual && !(self.adaptive[k] && flag("adaptive_use")) {
            return no("manual only");
        }
        if has_op("dream_call") {
            let d = self.dream(k);
            if d["active"] == json!(true) || d["used"].as_i64().unwrap_or(0) >= 3 {
                return no("dream limit");
            }
        }
        if matches!(window.as_str(), "before" | "miss" | "hurt")
            && self.dream(j)["engaged"] == json!(true)
            && !flag("free")
        {
            return no("engaged");
        }
        let blocker = self.op(
            "action_window",
            json!({
                "window": window,
                "free": flag("free"),
                "own_turn": k == self.i,
                "swift": self.swift,
                "swift_debt": self.s["units"][k]["swift_debt"],
                "reactions": self.s["units"][k]["reactions"],
            }),
        )?;
        if blocker == json!("swift unavailable") {
            return no("swift unavailable");
        }
        if window == "swift" && flag("lock_prepared") {
            let mut follow = false;
            for n in self.policy_all(k) {
                let r_sheets = Rc::clone(&self.sheets);
                let r = &r_sheets[k]["rules"][n.as_str()];
                if r["time"] == json!("main") && r.get("prepared") != Some(&json!(true)) && self.eligible(k, &n, manual)?.is_none() {
                    follow = true;
                    break;
                }
            }
            if !follow {
                return no("no recovery follow-up");
            }
        }
        if let Some(b) = blocker.as_str() {
            return no(b);
        }
        let mut hp_limit = rule.get("max_current_hp").and_then(Value::as_i64);
        if self.adaptive[k] && has_op("heal") {
            hp_limit = hp_limit.map(|h| h.max(self.ni(k, "max_hp") / 4));
        }
        if hp_limit.is_some_and(|h| self.ni(k, "hp") > h) {
            return no("health threshold");
        }
        match rule.get("when").and_then(Value::as_str) {
            Some("critical_hp") if self.ni(k, "hp") * 4 > self.ni(k, "max_hp") => return no("above critical health"),
            Some("first_turn") if self.s["units"][k]["turns"] != json!(1) => return no("opening turn passed"),
            Some("injured") if self.ni(k, "hp") >= self.ni(k, "max_hp") => return no("uninjured"),
            Some("spent") if self.s["units"][k]["spent"].as_array().is_some_and(Vec::is_empty) => return no("nothing spent"),
            Some("would_hit") if !wflag(self, "would_hit") => return no("no incoming hit"),
            _ => {}
        }
        // abilities.Turn.eligible: a rule that only heals ability damage,
        // left to the fighter's own choice, waits for damage it can heal.
        let rule = self.rule(k, name);
        let effects: &[Value] = rule["effects"].as_array().map_or(&[], Vec::as_slice);
        if !manual && !effects.is_empty() && effects.iter().all(|e| e["op"] == "ability_heal") {
            let mods = &self.s["units"][k]["mods"];
            let own = |e: &&Value| e.get("target").and_then(Value::as_str).unwrap_or("self") == "self";
            if !effects.iter().filter(own).any(|e| heals_loss(e, mods)) {
                return no("no ability damage to heal");
            }
        }
        Ok(None)
    }

    /// tactics.select: deterministic priorities from the actor's state and
    /// the legal actions. Returns the ranked names (negative scores dropped)
    /// and each name's reason.
    /// tactics.select: a reserve_save actor on its last reaction keeps it
    /// while a save reroll it may use is ready.
    fn reserves_save(&mut self, i: usize) -> R<bool> {
        let listed = self.s.get("reserve_save").and_then(Value::as_array).is_some_and(|l| l.contains(&json!(i)));
        if !listed || self.s["units"][i]["reactions"] != json!(1) {
            return Ok(false);
        }
        let policy = self.policy(i);
        for n in self.policy_all(i) {
            let r_sheets = Rc::clone(&self.sheets);
            let r = &r_sheets[i]["rules"][n.as_str()];
            if r["time"] == json!("save")
                && policy.contains(&n)
                && !r.get("free").is_some_and(truthy)
                && r["effects"].as_array().is_some_and(|l| l.iter().any(|e| e["op"] == json!("reroll")))
                && self.eligible(i, &n, false)?.is_none()
            {
                return Ok(true);
            }
        }
        Ok(false)
    }

    fn select(&mut self, i: usize, window: &str, legal: &[String]) -> R<(Vec<String>, Map<String, Value>)> {
        let hp = self.ni(i, "hp");
        let maximum = self.ni(i, "max_hp");
        let u: Value = {
            let unit = &self.s["units"][i];
            let mut m = Map::new();
            for key in ["assessed", "pressure", "saw_idle"] {
                if let Some(v) = unit.get(key) {
                    m.insert(key.into(), v.clone());
                }
            }
            Value::Object(m)
        };
        let cautious = self.cautious[i];
        let caution = self.caution[i];
        let known = self.other(i).and_then(|t| u.get("assessed").and_then(|a| a.get(t.to_string()))).cloned();
        let mut reasons = Map::new();
        let mut scores = Vec::new();
        for name in legal {
            let rule_sheets = Rc::clone(&self.sheets);
            let rule = &rule_sheets[i]["rules"][name];
            let effects = rule["effects"].as_array().cloned().unwrap_or_default();
            let has = |op: &str| effects.iter().any(|e| e["op"] == json!(op));
            let flag = |k: &str| rule.get(k).is_some_and(truthy);
            // tactics.py: skip a spell-resistance effect whose best check
            // cannot reach the observed resistance.
            let mut beyond = false;
            if let Some(k) = known.as_ref().filter(|k| truthy(k)) {
                for e in &effects {
                    if truthy(e.get("sr").unwrap_or(&Value::Null)) || e.get("ray_cl").is_some() {
                        let cl = e.get("cl").or(e.get("ray_cl")).cloned().unwrap_or(json!(0));
                        let (Some(cl), Some(sr)) = (cl.as_i64().filter(|_| is_int(&cl)), k["sr"].as_i64()) else {
                            return unsupported("spell resistance check");
                        };
                        if cl + 20 < sr {
                            beyond = true;
                            break;
                        }
                    }
                }
            }
            let (score, why): (i64, &str) = if has("inspect_resistance") {
                if !cautious || known.is_some() {
                    (-1, "inspection unavailable by policy or already complete")
                } else if self.distance(i) > 5.0 {
                    (15, "inspect at distance and reserve the swift action up close")
                } else {
                    (-1, "inspect at distance and reserve the swift action up close")
                }
            } else if beyond {
                (-1, "observed spell resistance exceeds maximum check")
            } else if window == "before" && !flag("free") && self.reserves_save(i)? {
                (-1, "reserve last reaction for a save reroll")
            } else if flag("deflect") {
                (100, "free eligible deflection")
            } else if window == "swift" && flag("lock_prepared") {
                let mut ready = false;
                for n in self.policy_all(i) {
                    let r_sheets = Rc::clone(&self.sheets);
                    let r = &r_sheets[i]["rules"][n.as_str()];
                    if r.get("prepared").is_some_and(truthy)
                        && r["time"] == json!("main")
                        && self.eligible(i, &n, false)?.is_none()
                    {
                        ready = true;
                        break;
                    }
                }
                if ready {
                    (-1, "retain a legal prepared main action")
                } else {
                    (70, "recover expended options while an ordinary action is legal")
                }
            } else if window == "swift" && flag("stance_change") {
                let mut want_guard = hp * 2 <= maximum || u.get("pressure").is_some_and(truthy);
                let unseen = cautious && !u.get("saw_idle").is_some_and(truthy);
                if unseen && !want_guard && caution < 0 {
                    // Slightly lower caution drops only the guard for an
                    // opponent not yet seen idle.
                    (if rule["stance_change"] == json!("guard") { -1 } else { 45 },
                     "press before seeing the opponent idle (lower caution)")
                } else if (rule["stance_change"] == json!("guard")) == (want_guard || unseen) {
                    want_guard = want_guard || unseen;
                    (45, if want_guard { "guard under pressure" } else { "increase damage while healthy" })
                } else {
                    (-1, "keep current stance")
                }
            } else if window == "main" && has("release") {
                (95, "escape restraint")
            } else if window == "main" && has("purge") {
                (85, "remove ongoing impairment")
            } else if window == "main" && has("heal") {
                if cautious && hp * 3 > maximum && !u.get("saw_idle").is_some_and(truthy) {
                    (-1, "preserve main action under pressure")
                } else {
                    (if hp * 4 <= maximum { 75 } else { -1 }, "reserve healing until quarter health")
                }
            } else if window == "main" && flag("opening") {
                (60, "test the observed opening")
            } else if window == "main"
                && flag("prepared")
                && effects.iter().any(|e| e.get("scale").and_then(Value::as_f64).unwrap_or(1.0) > 1.0)
            {
                (55, "use stronger prepared check")
            } else if window == "main" && flag("prepared") {
                (50, "use prepared action before recovery")
            } else {
                (0, "sheet priority")
            };
            reasons.insert(name.clone(), json!(why));
            scores.push((name.clone(), score));
        }
        let mut ranked: Vec<(String, i64)> = scores.into_iter().filter(|(_, s)| *s >= 0).collect();
        ranked.sort_by_key(|(_, s)| -s);
        Ok((ranked.into_iter().map(|(n, _)| n).collect(), reasons))
    }

    /// abilities.Turn.fire for one window.
    /// abilities.Turn.casting_lost.
    fn casting_lost(&mut self, i: usize, reason: &str) {
        let casting = self.s["units"][i].as_object_mut().and_then(|u| u.remove("casting")).unwrap_or(Value::Null);
        self.event(json!({"actor": i, "casting_lost": casting["rule"], "reason": reason}));
    }

    /// abilities.Turn.concentrate: the main action of a caster in the middle
    /// of a multi-second casting. Ok(Some(None)) when the main action is
    /// spent, Ok(Some(Some(rule))) when the casting completes, Ok(None) when
    /// another declared action aborted it.
    fn concentrate(&mut self, i: usize, chosen: &Option<Value>) -> R<Option<Option<String>>> {
        let name = py_str(&self.s["units"][i]["casting"]["rule"]);
        if chosen.as_ref().is_some_and(|c| c != &json!(name)) {
            self.casting_lost(i, "aborted");
            return Ok(None);
        }
        let distracted = self.s["units"][i]["casting"]
            .as_object_mut()
            .and_then(|c| c.remove("distracted"))
            .is_some_and(|d| d == json!(true));
        let hp = self.ni(i, "hp");
        let ready = self.rule(i, &name).get("ready_time") == Some(&json!(true));
        let d20 = self.rule(i, &name).get("cast_concentration").cloned();
        if let Some(check) = d20 {
            // abilities.Turn.concentrate: the SRD 3.5 Concentration check for
            // damage taken while casting, DC 10 + damage + spell level.
            let damage = self.s["units"][i]["casting"]["hp"].as_i64().unwrap_or(0) - hp;
            if damage > 0 {
                let dc = 10 + damage + check["spell_level"].as_i64().unwrap_or(0);
                let skill_mod = self.skill_mod(i, "concentration");
                let total = self.die(20)? + check["bonus"].as_i64().unwrap_or(0) + skill_mod;
                let mut e = json!({"actor": i, "concentration": total, "dc": dc, "interrupted": name});
                if skill_mod != 0 {
                    e["skill_mod"] = json!(skill_mod);
                }
                self.event(e);
                if total < dc {
                    for (pool, n) in self.costs(i, &name) {
                        let left = self.left(i, &pool);
                        self.set_left(i, &pool, json!(left - n));
                    }
                    self.casting_lost(i, "concentration");
                    return Ok(Some(None));
                }
            }
        } else if (distracted || hp < self.s["units"][i]["casting"]["hp"].as_i64().unwrap_or(0)) && !ready {
            let attrs = &self.sheets[i]["card"]["native_attributes"];
            let will = match attrs.get("will") {
                None => attrs.get("iq"),
                found => found,
            };
            let Some(will) = will.filter(|v| is_int(v)).and_then(Value::as_i64) else {
                return reject("concentration needs the caster's Will");
            };
            let target = will - 3;
            let rolls = [self.die(6)?, self.die(6)?, self.die(6)?];
            let kept = gurps_success(rolls.iter().sum(), target).0;
            self.event(json!({"actor": i, "concentration_roll": name, "will": target, "rolls": rolls, "kept": kept}));
            if !kept {
                self.casting_lost(i, "concentration");
                return Ok(Some(None));
            }
        }
        let turns = self.s["units"][i]["turns"].clone();
        let casting = &mut self.s["units"][i]["casting"];
        let left = casting["left"].as_i64().unwrap_or(1) - 1;
        casting["left"] = json!(left);
        casting["hp"] = json!(hp);
        casting["turn"] = turns;
        if left > 0 {
            self.event(json!({"actor": i, "concentrating": name, "left": left}));
            return Ok(Some(None));
        }
        if let Some(u) = self.s["units"][i].as_object_mut() {
            u.remove("casting");
        }
        if let Some(reason) = self.eligible(i, &name, true)? {
            self.event(json!({"actor": i, "casting_lost": name, "reason": reason}));
            return Ok(Some(None));
        }
        Ok(Some(Some(name)))
    }

    fn fire(&mut self, k: usize, window: &str, chosen: Option<Value>) -> R<bool> {
        // roster.Turn.fire: a Ready declared this turn takes the main action.
        if k == self.i && window == "main" {
            if let Some(declaration) = self.declaration.clone() {
                self.s["held"][self.ids[k].clone()] = declaration.clone();
                self.event(json!({"actor": k, "ready": declaration}));
                return Ok(true);
            }
        }
        let mut chosen = chosen;
        let mut completing = false;
        if window == "main" && k == self.i && self.s["units"][k].get("casting").is_some() {
            match self.concentrate(k, &chosen)? {
                Some(None) => return Ok(true),
                Some(Some(name)) => {
                    chosen = Some(json!(name));
                    completing = true;
                }
                None => {}
            }
        }
        let mut entries = Vec::new();
        for name in self.policy(k) {
            if self.rule(k, &name)["time"] != json!(window) {
                continue;
            }
            let reason = self.eligible(k, &name, chosen.is_some())?;
            entries.push(json!([name, reason]));
        }
        let named = chosen.as_ref().and_then(|c| c.as_str().map(String::from));
        let out = self.op(
            "window_choices",
            json!({"window": window, "entries": entries, "chosen": named}),
        )?;
        let legal: Vec<String> = out["legal"]
            .as_array()
            .map(|l| l.iter().filter_map(|x| x.as_str().map(String::from)).collect())
            .unwrap_or_default();
        let (mut ranked, mut reasons) = (legal.clone(), Map::new());
        if self.adaptive[k] && chosen.is_none() {
            (ranked, reasons) = self.select(k, window, &legal)?;
        } else if chosen.is_none() && self.tiers {
            // Per-fighter skill tiers: a novice takes sheet order.
            reasons = legal.iter().map(|n| (n.clone(), json!("sheet order (novice tier)"))).collect();
        }
        if self.trace && (!legal.is_empty() || out["rejected"].as_object().is_some_and(|r| !r.is_empty())) {
            let preferred = match &chosen {
                Some(c) => c.clone(),
                None => ranked.first().map_or(Value::Null, |n| json!(n)),
            };
            self.event(json!({
                "decision": window,
                "actor": k,
                "legal": legal,
                "rejected": out["rejected"],
                "reasons": reasons,
                "preferred": preferred,
            }));
        }
        let choices = match &chosen {
            Some(c) => {
                if !c.is_string() {
                    return reject(format!("illegal {window} action {} (unavailable)", py_str(c)));
                }
                if let Some(error) = out["error"].as_str() {
                    return reject(error);
                }
                vec![py_str(c)]
            }
            None => ranked,
        };
        if window == "hurt" && chosen.is_none() {
            let pairs: Vec<Value> = choices
                .iter()
                .map(|n| json!([n, self.rule(k, n).get("additional").is_some_and(|a| a == &json!(true))]))
                .collect();
            let split = self.op("hurt_split", json!({ "choices": pairs }))?;
            let primary = split[0].as_str().map(String::from);
            let additional: Vec<String> = split[1]
                .as_array()
                .map(|l| l.iter().filter_map(|x| x.as_str().map(String::from)).collect())
                .unwrap_or_default();
            let mut used = match primary {
                Some(p) => self.fire(k, window, Some(json!(p)))?,
                None => false,
            };
            for n in additional {
                if self.eligible(k, &n, false)?.is_none() {
                    used = self.fire(k, window, Some(json!(n)))? || used;
                }
            }
            return Ok(used);
        }
        let Some(name) = choices.first().cloned() else {
            return Ok(false);
        };
        if self.depth >= 12 {
            return reject("cyclic reaction chain");
        }
        if !self.before_action(k, window, &name)? {
            return Ok(false);
        }
        // abilities.Turn.fire: the first second of a multi-second casting.
        let seconds = self.rule(k, &name).get("seconds").and_then(Value::as_i64).unwrap_or(1);
        if window == "main" && k == self.i && seconds > 1 && !completing {
            let hp = self.ni(k, "hp");
            let turns = self.s["units"][k]["turns"].clone();
            self.s["units"][k]["casting"] = json!({"rule": name, "left": seconds - 1, "hp": hp, "turn": turns});
            self.event(json!({"actor": k, "casting": name, "seconds": seconds, "left": seconds - 1}));
            return Ok(true);
        }
        if let Some(group) = self.selected_purge_group(k, &name) {
            let held = self.s["units"][k]["mods"].as_array().is_some_and(|ms| ms.iter().any(|m| m["group"] == json!(group)));
            if !held {
                self.event(json!({"actor": k, "cancelled": name, "reason": "selected condition expired"}));
                return Ok(false);
            }
        }
        let rule_sheets = Rc::clone(&self.sheets);
        let rule = &rule_sheets[k]["rules"][name.as_str()];
        if let Some((label, amount, source)) = self.pending_expertise.clone() {
            if k == self.i && window == "main" && name == label {
                self.s["units"][k]["expertise"] = json!(amount);
                self.pending_expertise = None;
                self.event(json!({"actor": k, "expertise_declaration": amount, "source": source}));
            }
        }
        // abilities.Turn.fire: an observed opening is noticed, read against
        // the target's attention, then contested; it takes the first slot.
        if let Some(o) = rule.get("opening") {
            let j = self.other(k).expect("eligible opening has a target");
            let status = o["status"].as_str().unwrap_or("").to_string();
            // Ruling 8 (#160): eligibility reads only what the actor sees; the
            // opponent's contest entry is consulted here, when the attempt fires.
            let target = self.sheets[j]["card"]
                .get("contests")
                .and_then(|c| c.get(status.as_str()))
                .filter(|t| !t.is_null())
                .cloned();
            let at = |key: &str| o[key].as_i64().unwrap_or(0);
            let unit = self.s["units"][k].as_object_mut().expect("validated unit");
            let observed = unit.entry("observed").or_insert_with(|| json!([]));
            observed.as_array_mut().expect("validated observed").push(json!(name));
            // Nothing on the opponent answers this opening: the attempt spends
            // the once-per-bout check without a roll, and the window chooses again.
            let Some(target) = target else {
                self.event(json!({"actor": k, "opening": status, "recognized": false, "absent": true, "slot_spent": false}));
                return self.fire(k, window, None);
            };
            let notice = self.die(20)? + at("notice");
            let mut seen = notice >= at("dc");
            self.event(json!({"actor": k, "opening": status, "notice": notice, "recognized": seen}));
            let n = self.events.len() - 1;
            if seen {
                let read = self.die(20)? + at("notice");
                let attention = self.die(20)? + target["attention"].as_i64().unwrap_or(0);
                self.events[n]["read"] = json!(read);
                self.events[n]["attention"] = json!(attention);
                seen = read > attention;
            }
            self.events[n]["slot_spent"] = json!(seen);
            if !seen {
                return self.fire(k, window, None);
            }
            let score = self.die(20)? + at("contest") + self.mod_sum(k, "accuracy");
            let mut defense = self.die(20)? + target["defense"].as_i64().unwrap_or(0);
            self.events[n]["score"] = json!(score);
            self.events[n]["defense"] = json!(defense);
            if let Some(pool) = target.get("reroll_pool").and_then(Value::as_str) {
                if score > defense && self.left(j, pool) > 0 {
                    let left = self.left(j, pool);
                    self.set_left(j, &pool, json!(left - 1));
                    defense = self.die(20)? + target["defense"].as_i64().unwrap_or(0);
                    self.events[n]["replacement"] = json!(defense);
                    self.events[n]["pool"] = json!(pool);
                }
            }
            self.events[n]["changed"] = json!(score > defense);
            if score > defense {
                self.s["units"][j]["statuses"].as_array_mut().expect("validated statuses").push(json!(status));
                self.lost(j, &status)?;
            }
        }
        let free = rule.get("free") == Some(&json!(true));
        // spend_window: the swift action or a reaction.
        let reaction = matches!(window, "before" | "miss" | "hurt" | "save" | "pre_save" | "targeted");
        if window == "swift" || (reaction && !free) {
            let out = self.op(
                "spend_window",
                json!({"window": window, "free": free, "own_turn": k == self.i, "swift": self.swift,
                       "swift_debt": self.s["units"][k]["swift_debt"], "reactions": self.s["units"][k]["reactions"]}),
            )?;
            self.swift = out[0].as_bool().unwrap_or(false);
            self.s["units"][k]["swift_debt"] = out[1].clone();
            self.s["units"][k]["reactions"] = out[2].clone();
        }
        // commit_ability: pay the pools, spend a prepared ability, start its cooldown.
        let costs = self.costs(k, &name);
        let prepared = rule.get("prepared") == Some(&json!(true));
        let cooldown = rule.get("cooldown").and_then(Value::as_i64).unwrap_or(0);
        if !costs.is_empty() || prepared || cooldown != 0 {
            let pools: Vec<Value> = costs.iter().map(|(p, n)| json!([self.left(k, p), n])).collect();
            let out = self.op(
                "commit_ability",
                json!({"turns": self.s["units"][k]["turns"], "cooldown": cooldown, "prepared": prepared,
                       "pools": pools}),
            )?;
            for ((pool, _), balance) in costs.iter().zip(out[0].as_array().cloned().unwrap_or_default()) {
                self.set_left(k, &pool, balance);
            }
            if out[1] == json!(true) {
                if let Some(spent) = self.s["units"][k]["spent"].as_array_mut() {
                    spent.push(json!(name));
                }
            }
            if !out[2].is_null() {
                self.s["units"][k]["cool"][name.as_str()] = out[2].clone();
            }
        }
        // abilities.recharge_after_use: roll a 3.5 lock, or empty a 5e recharge.
        if let Some(r) = rule.get("recharge").cloned() {
            if let Some(rounds) = r.get("rounds").and_then(Value::as_str) {
                let n = self.roll(rounds)?;
                let turns = self.s["units"][k]["turns"].as_i64().unwrap_or(0);
                self.s["units"][k]["cool"][name.as_str()] = json!(turns + n);
                self.event(json!({"actor": k, "recharge": name, "rounds": n}));
            } else {
                let Some(u) = self.s["units"][k].as_object_mut() else { return unsupported("unit record") };
                match u.entry("recharging").or_insert_with(|| json!([])).as_array_mut() {
                    Some(list) => list.push(json!(name)),
                    None => return unsupported("recharging abilities"),
                }
            }
        }
        if rule.get("lock_prepared") == Some(&json!(true)) {
            self.lock = true;
        }
        let cost = rule.get("cost").cloned().unwrap_or(json!({}));
        self.event(json!({"actor": k, "ability": name, "time": window, "cost": cost}));
        let card = &self.sheets[k]["card"];
        let chance = card["armor_spell_failure"].as_i64().unwrap_or(0);
        let casting = &self.s["actors"][k]["spells"][&name]["armor_casting"];
        let tradition = casting["tradition"].as_str();
        if chance > 0 && casting["somatic"] == json!(true) && tradition != Some("divine")
            && !(tradition == Some("bard") && card["armor_category"] == json!("light")) {
            let roll = self.die(100)?;
            let failed = roll <= chance;
            self.event(json!({"actor": k, "spell_failure": name, "chance": chance, "roll": roll, "failed": failed}));
            if failed {
                return Ok(true);
            }
        }
        // roster.Turn.begin_effects: a hostile action ends ordinary
        // invisibility before it resolves.
        if self.breaks_concealment(k, &name) {
            self.end_ordinary_invisibility(k, &name);
        }
        // roster.Turn.begin_effects: a sustained spell rolls past spell
        // resistance, then keeps running for its remaining rounds. A failed
        // roll ends the ability with its costs paid.
        if let Some(spec) = self.s["actors"][k].get("sustain").and_then(|x| x.get(&name)).cloned() {
            let Some(j) = self.other(k) else {
                return unsupported("sustained spell without a target");
            };
            if let Some(cl) = spec.get("cl") {
                let mut face = self.die(20)?;
                if self.mod_sum(k, "sovereignty") != 0 {
                    face = face.max(self.die(20)?);
                }
                let sr = self.sr(j);
                let Some(target) = sr.as_i64() else {
                    return unsupported("spell resistance");
                };
                let level = cl.as_i64().expect("checked caster level");
                self.event(json!({"actor": k, "spell": name, "roll": face, "cl": cl, "sr": sr}));
                let pierced = self.op("d20_check", json!({"raw": face, "total": face + level, "target": target, "natural": false}))?;
                if pierced != json!(true) {
                    return Ok(true);
                }
            }
            let rounds = spec["rounds"].as_i64().expect("checked rounds");
            if rounds > 1 {
                let unit = self.s["units"][k].as_object_mut().expect("validated unit");
                let ongoing = unit.entry("ongoing").or_insert_with(|| json!([]));
                ongoing.as_array_mut().expect("checked ongoing").push(json!({"name": name, "target": j, "left": rounds - 1}));
            }
        }
        if let Some(mut field) = self.s["actors"][k].get("fields").and_then(|f| f.get(&name)).cloned() {
            if name == "Darkness" && (0..self.ids.len()).any(|j|
                self.mod_sum(j, "optical_darkvision") != 0 || self.mod_sum(j, "optical_infravision") != 0)
            {
                if let Some(tags) = field["tags"].as_array_mut() {
                    if !tags.iter().any(|tag| tag == "magical_darkness") {
                        tags.push(json!("magical_darkness"));
                    }
                }
            }
            self.field(k, &field)?;
        }
        self.depth += 1;
        let forms = rule.get("forms").and_then(Value::as_array).cloned();
        let selected = self.selected_purge_group(k, &name);
        // abilities.Turn.fire: the rule whose effects run (POWER_FIELD).
        let firing = self.firing.replace(name.clone());
        for mut e in rule["effects"].as_array().cloned().unwrap_or_default() {
            if self.done() || self.disabled(k) {
                break;
            }
            if forms.as_ref().is_some_and(|f| !f.contains(&self.s["units"][k]["form"])) {
                break;
            }
            if let (Some(group), true) = (&selected, e["op"] == json!("purge")) {
                e["groups"] = json!([group]);
            }
            if window == "main" && k == self.i && self.charge_attack.as_deref() == Some(name.as_str()) {
                e["accuracy"] = json!(e["accuracy"].as_i64().expect("charge attack accuracy") + 2 + self.mod_sum(k, "charge_accuracy"));
                e["offsets"] = json!([0]);
                // abilities.Turn.fire: Brutal Charge's damage on the charge attack.
                let extra = self.mod_sum(k, "charge_damage");
                if extra != 0 {
                    if let Some(bonus) = e.get("bonus").map_or(Some(0), Value::as_i64) {
                        e["bonus"] = json!(bonus + extra);
                    }
                }
            }
            if matches!(e["op"].as_str(), Some("summon" | "weapon_boon")) {
                // abilities.Turn.fire: the record keeps the rule that fired.
                e["_rule"] = json!(name);
            }
            if e["op"] == json!("profile") {
                if let Some(boon) = self.weapon_boon_rider(k, &rule, &e) {
                    e["_boon_rider"] = boon;
                }
            }
            if rule.get("opening").is_some() {
                let mut e = e.clone();
                e["_spent_slot"] = json!(true);
                self.effect(k, &e)?;
            } else {
                self.effect(k, &e)?;
            }
        }
        self.firing = firing;
        if let Some(n) = rule.get("fatigue").and_then(Value::as_i64).filter(|n| *n != 0) {
            let f = self.s["units"][k]["fatigue"].as_i64().unwrap_or(0);
            self.s["units"][k]["fatigue"] = json!(f + n);
        }
        self.depth -= 1;
        Ok(true)
    }

    /// roster.Turn.begin_effects: a field ability lays a zone on its
    /// caster (or on its target) for the field's rounds, from this round.
    fn field(&mut self, k: usize, field: &Value) -> R<()> {
        let centre = if field.get("target").is_some_and(truthy) {
            match self.other(k) {
                Some(j) => j,
                None => return unsupported("targeted field without a target"),
            }
        } else {
            k
        };
        self.lay_zone(k, centre, field, None).map(|_| ())
    }

    /// roster.Turn.lay_zone: a field's zone on creature `centre` from this
    /// round for the field's rounds; `extra` adds a persistent area's owner
    /// and effects. Returns the zone's index.
    fn lay_zone(&mut self, k: usize, centre: usize, field: &Value, extra: Option<Value>) -> R<usize> {
        let at = self.s["actors"][centre]["position"].as_array().cloned().unwrap_or_default();
        let half = field["half"].as_array().cloned().unwrap_or_default();
        // Python arithmetic: int with int stays int, else float.
        let shift = |v: &Value, h: &Value, sign: i64| -> Option<Value> {
            match (v.as_i64().filter(|_| is_int(v)), h.as_i64().filter(|_| is_int(h))) {
                (Some(v), Some(h)) => v.checked_add(sign * h).map(|x| json!(x)),
                _ => Some(json!(v.as_f64()? + sign as f64 * h.as_f64()?)),
            }
        };
        let corner = |sign: i64| -> Option<Vec<Value>> { at.iter().zip(&half).map(|(v, h)| shift(v, h, sign)).collect() };
        let (Some(low), Some(high)) = (corner(-1), corner(1)) else {
            return unsupported("field zone");
        };
        let rounds = field["rounds"].as_i64().expect("checked field rounds");
        let mut zone = json!({"min": low, "max": high, "tags": field["tags"].clone(), "start": self.round,
                              "end": self.round + rounds - 1});
        if let Some(radius) = field.get("radius") {
            zone["radius"] = radius.clone();
        }
        if let Some(Value::Object(extra)) = extra {
            for (key, v) in extra {
                zone[key.as_str()] = v;
            }
        }
        // terrain.validate: the reference raises on a zone it cannot use.
        if !valid_zone(&zone) {
            return unsupported("field zone");
        }
        let zones = self.s.as_object_mut().expect("validated state").entry("zones").or_insert_with(|| json!([]));
        let list = zones.as_array_mut().expect("validated zones");
        list.push(zone.clone());
        let index = list.len() - 1;
        self.event(json!({"actor": k, "created": zone}));
        Ok(index)
    }

    /// abilities.Turn.effect: the target, immunity, the value, then the op.
    fn effect(&mut self, i: usize, e: &Value) -> R<()> {
        let op = match e["op"].as_str() {
            Some(op) => op.to_string(),
            None => return unsupported("effect without an op"),
        };
        // roster.Turn.effect: summons, disarms and areas first.
        match op.as_str() {
            "weapon_boon" => return self.bind_weapon_boon(i, e),
            "summon" => return self.summon(i, e),
            "dismiss" => return self.dismiss(i, e),
            "disarm" => {
                if e.as_object().is_some_and(|m| m.len() != 2) || e["target"] != json!("other") {
                    return unsupported("disarm effect");
                }
                let Some(target) = self.other(i) else {
                    return unsupported("disarm without an opponent");
                };
                if self.disarm_available(i, target) {
                    self.disarm(i, target)?;
                }
                return Ok(());
            }
            _ => {}
        }
        if e.get("cone").is_some() {
            if op != "energy" {
                return unsupported("cone effect");
            }
            return self.cone(i, e);
        }
        if e.get("line").is_some() {
            if op != "energy" {
                return unsupported("line effect");
            }
            return self.line(i, e);
        }
        if matches!(op.as_str(), "energy" | "frighten") && e.get("radius").is_some() {
            return self.burst(i, e);
        }
        if op == "area" {
            return self.area(i, e);
        }
        self.base_effect(i, e, &op)
    }

    /// roster.Turn.area: a persistent area of effect laid as a zone where it
    /// is cast (on the caster, or on its target with center "other") for its
    /// rounds, then applied at once to each enemy inside it.
    fn area(&mut self, i: usize, e: &Value) -> R<()> {
        let at = if e.get("center") == Some(&json!("other")) {
            match self.other(i) {
                Some(j) => j,
                None => return unsupported("area without a target"),
            }
        } else {
            i
        };
        let radius = e["radius"].clone();
        let field = json!({"half": [radius.clone(), radius.clone(), radius.clone()], "rounds": e["rounds"].clone(),
                           "tags": e.get("tags").cloned().unwrap_or(json!([])), "radius": radius});
        // The kernel's maps are sorted: the reference stores the effects in
        // that key order.
        let occupant = e.get("pulse") == Some(&json!("occupant"));
        if e["effects"].as_array().is_some_and(Vec::is_empty) {
            // A cloud (abilities.validate_area): its tags only, no owner or pulse.
            return self.lay_zone(i, at, &field, None).map(|_| ());
        }
        let mut extra = json!({"owner": i, "effects": e["effects"].clone()});
        if occupant {
            extra["pulse"] = json!("occupant");
        }
        for key in ["enter", "drift", "seek"] {
            if let Some(v) = e.get(key) {
                extra[key] = v.clone();
            }
        }
        if e.get("drift").is_some() {
            extra["away"] = self.s["actors"][i]["position"].clone();
        }
        let index = self.lay_zone(i, at, &field, Some(extra))?;
        if occupant {
            return Ok(());
        }
        self.area_tick(i, index, None)
    }

    /// roster.Turn.area_tick: each enemy of the owner inside the area with a
    /// clear line from its centre, nearest first, takes each of its effects;
    /// with `only` (an occupant's turn start) just that creature, and nothing
    /// is recorded when it is not inside.
    fn area_tick(&mut self, i: usize, index: usize, only: Option<usize>) -> R<()> {
        let zone = self.s["zones"][index].clone();
        let (Some(low), Some(high), Some(radius)) = (coords(&zone["min"]), coords(&zone["max"]), zone["radius"].as_f64()) else {
            return unsupported("area zone");
        };
        let center: P = [(low[0] + high[0]) / 2.0, (low[1] + high[1]) / 2.0, (low[2] + high[2]) / 2.0];
        let centre_at = json!([center[0], center[1], center[2]]);
        let mut targets: Vec<usize> = self
            .enemies(i)
            .into_iter()
            .filter(|&j| {
                only.map_or(true, |o| o == j)
                    && dist(center, self.pos(j)) <= radius
                    && self.clear(&centre_at, &self.s["actors"][j]["position"], &["solid", "barrier"])
            })
            .collect();
        if only.is_some() && targets.is_empty() {
            return Ok(());
        }
        // Python's sort is stable, as is sort_by.
        targets.sort_by(|a, b| {
            dist(center, self.pos(*a)).partial_cmp(&dist(center, self.pos(*b))).unwrap_or(std::cmp::Ordering::Equal)
        });
        let ids: Vec<Value> = targets.iter().map(|&j| self.s["actors"][j]["id"].clone()).collect();
        self.event(json!({"actor": i, "area": index, "targets": ids}));
        self.area_apply(i, index, &zone, targets)
    }

    /// roster.Turn.area_apply: each target, in turn, takes each of the
    /// area's effects from its owner `i` while it is present.
    fn area_apply(&mut self, i: usize, index: usize, zone: &Value, targets: Vec<usize>) -> R<()> {
        let effects = zone["effects"].as_array().cloned().unwrap_or_default();
        let old = self.pair;
        for j in targets {
            for e in &effects {
                if self.present(j) {
                    self.pair = Some((i, j));
                    // An entanglement without rounds lasts while the area does
                    // (roster.Turn.area_tick, Turn::entangle_tick).
                    let mut e = e.clone();
                    if e["op"] == json!("entangle") && e.get("rounds").is_none() {
                        e["zone"] = json!(index);
                    }
                    let result = self.effect(i, &e);
                    if result.is_err() {
                        self.pair = old;
                        return result;
                    }
                }
            }
        }
        self.pair = old;
        Ok(())
    }

    /// roster.Turn.enter_areas: a move segment `from`→`dest` that carries
    /// creature `i` into an entry area of a present enemy from outside it;
    /// the owner applies the area's effects to `i`, once per area and
    /// creature for "turn" in this turn. The entry point needs a clear line from the
    /// area's centre. Returns whether any area acted.
    fn enter_areas(&mut self, i: usize, from: &Value, dest: &Value) -> R<bool> {
        let mut acted = false;
        let count = self.s.get("zones").and_then(Value::as_array).map_or(0, Vec::len);
        let (Some(start), Some(end)) = (coords(from), coords(dest)) else {
            return Ok(false);
        };
        for index in 0..count {
            let zone = self.s["zones"][index].clone();
            let Some(mode) = zone.get("enter").and_then(Value::as_str) else {
                continue;
            };
            let Some(owner) = zone.get("owner").and_then(Value::as_u64).map(|o| o as usize) else {
                continue;
            };
            let (first, last) = (zone["start"].as_i64().unwrap_or(1), zone["end"].as_i64().unwrap_or(i64::MAX));
            if !(first <= self.round && self.round <= last)
                || !self.present(owner)
                || !self.enemies(owner).contains(&i)
                || !self.present(i)
                || (mode == "turn" && self.entered_areas.contains(&(index, i)))
            {
                continue;
            }
            let (Some(low), Some(high), Some(radius)) = (coords(&zone["min"]), coords(&zone["max"]), zone["radius"].as_f64()) else {
                return unsupported("area zone");
            };
            let center: P = [(low[0] + high[0]) / 2.0, (low[1] + high[1]) / 2.0, (low[2] + high[2]) / 2.0];
            if dist(center, start) <= radius {
                continue;
            }
            let Some((t, _)) = zone_span(from, dest, &zone) else {
                continue;
            };
            let at = lerp(start, end, t);
            if !self.clear(&json!([center[0], center[1], center[2]]), &at, &["solid", "barrier"]) {
                continue;
            }
            if !self.entered_areas.contains(&(index, i)) {
                self.entered_areas.push((index, i));
            }
            acted = true;
            let id = self.s["actors"][i]["id"].clone();
            self.event(json!({"actor": owner, "area": index, "entered": id}));
            self.area_apply(owner, index, &zone, vec![i])?;
        }
        Ok(acted)
    }

    /// roster.Turn.move_area: a drifting or seeking area moves along the
    /// ground before it acts at its owner's turn start.
    fn move_area(&mut self, i: usize, index: usize) -> R<()> {
        let zone = self.s["zones"][index].clone();
        let (Some(low), Some(high), Some(radius)) = (coords(&zone["min"]), coords(&zone["max"]), zone["radius"].as_f64()) else {
            return unsupported("area zone");
        };
        let center: P = [(low[0] + high[0]) / 2.0, (low[1] + high[1]) / 2.0, (low[2] + high[2]) / 2.0];
        let here: P = [center[0], center[1], 0.0];
        let (scale, offset) = if let Some(drift) = zone.get("drift").and_then(Value::as_f64) {
            let Some(toward) = coords(&zone["away"]) else {
                return unsupported("area zone");
            };
            let length = dist(here, [toward[0], toward[1], 0.0]);
            if length == 0.0 {
                return Ok(());
            }
            // Away from where the caster stood: the far side of the centre.
            (drift / length, [center[0] - toward[0], center[1] - toward[1]])
        } else {
            let Some(seek) = zone.get("seek").and_then(Value::as_f64) else {
                return unsupported("area zone");
            };
            let living: Vec<usize> =
                (0..self.n).filter(|&j| self.present(j) && self.s["actors"][j].get("living") == Some(&json!(true))).collect();
            if living.is_empty() || living.iter().any(|&j| dist(center, self.pos(j)) <= radius) {
                return Ok(());
            }
            // min(): the first of the nearest.
            let mut nearest = living[0];
            for &j in &living[1..] {
                if dist(center, self.pos(j)) < dist(center, self.pos(nearest)) {
                    nearest = j;
                }
            }
            let spot = self.pos(nearest);
            let length = dist(here, [spot[0], spot[1], 0.0]);
            if length == 0.0 {
                return Ok(());
            }
            let reach = if length < seek { length } else { seek };
            (reach / length, [spot[0] - center[0], spot[1] - center[1]])
        };
        let step = [offset[0] * scale, offset[1] * scale, 0.0];
        let low: Vec<f64> = (0..3).map(|c| low[c] + step[c]).collect();
        let high: Vec<f64> = (0..3).map(|c| high[c] + step[c]).collect();
        let moved: Vec<f64> = (0..3).map(|c| (low[c] + high[c]) / 2.0).collect();
        self.s["zones"][index]["min"] = json!(low);
        self.s["zones"][index]["max"] = json!(high);
        self.event(json!({"actor": i, "area": index, "moved": moved}));
        Ok(())
    }

    /// roster.Turn.effect for a radius: every enemy within it, the primary
    /// target first then by distance from the centre, up to `limit`.
    fn burst(&mut self, i: usize, e: &Value) -> R<()> {
        let Some(primary) = self.other(i) else {
            return unsupported("area without a target");
        };
        let Some(radius) = e["radius"].as_f64() else {
            return unsupported("area radius");
        };
        let frightening = e["op"] == "frighten";
        let center_actor = if frightening || e.get("center") == Some(&json!("other")) { primary } else { i };
        let center = self.pos(center_actor);
        let blast = e.get("weapon_blast").and_then(Value::as_str);
        if e.get("weapon_blast").is_some() {
            let valid = matches!(blast, Some("individual" | "shared"))
                && e["center"] == "other" && e["target"] == "other" && radius > 0.0
                && !["secondary", "limit", "packets", "only", "except", "by_type"]
                    .iter().any(|k| e.get(*k).is_some());
            if !valid {
                return unsupported("weapon blast");
            }
        }
        let mut targets = if blast.is_some() || frightening {
            self.s["order"].as_array().expect("checked roster order").iter()
                .filter_map(Value::as_u64).map(|j| j as usize)
                .filter(|&j| self.present(j) && self.same_plane(i, j)).collect()
        } else {
            self.enemies(i)
        };
        targets.sort_by(|a, b| {
            ((*a != primary), dist(center, self.pos(*a)))
                .partial_cmp(&((*b != primary), dist(center, self.pos(*b))))
                .unwrap_or(std::cmp::Ordering::Equal)
        });
        let limit = match e.get("limit") {
            None => 999.0,
            Some(v) if v.is_number() => v.as_f64().unwrap_or(999.0),
            Some(_) => return unsupported("area limit"),
        };
        let old = self.pair;
        let mut count = 0;
        let mut shared = None;
        let centre_at = self.s["actors"][center_actor]["position"].clone();
        for j in targets {
            if dist(center, self.pos(j)) > radius || !self.clear(&centre_at, &self.s["actors"][j]["position"], &["solid", "barrier"]) {
                continue;
            }
            if blast.is_some() && self.force_field_miss(i, j, true)? {
                continue;
            }
            if frightening {
                self.pair = Some((i, j));
                let result = self.frighten(i, j, e["dc"].as_i64().expect("checked frightened DC"));
                self.pair = old;
                result?;
                continue;
            }
            let mut sub = e.clone();
            let sub_record = sub.as_object_mut().expect("effect record");
            sub_record.remove("radius");
            sub_record.remove("weapon_blast");
            if blast == Some("shared") {
                let raw = match shared {
                    Some(value) => value,
                    None => {
                        let value = match &e["value"] {
                            n if is_int(n) => n.as_i64().unwrap_or(0),
                            Value::String(dice) => self.effect_roll(dice, e)?,
                            _ => return unsupported("weapon blast damage"),
                        };
                        shared = Some(value);
                        value
                    }
                };
                sub_record.insert("value".to_string(), json!(raw));
                sub_record.remove("empower");
                sub_record.remove("maximize");
            } else if j != primary {
                // roster reads value first, so an area without one fails there.
                let Some(v) = e.get("value") else {
                    self.pair = old;
                    return unsupported("area without a value");
                };
                sub["value"] = e.get("secondary").cloned().unwrap_or_else(|| v.clone());
            }
            self.pair = Some((i, j));
            let result = self.base_effect(i, &sub, "energy");
            self.pair = old;
            result?;
            count += 1;
            if count as f64 >= limit {
                break;
            }
        }
        self.pair = old;
        Ok(())
    }

    fn frighten(&mut self, i: usize, j: usize, dc: i64) -> R<()> {
        let card = &self.sheets[j]["card"];
        if card["effect_immunities"].as_array().is_some_and(|tags| tags.iter().any(|tag| {
            matches!(tag.as_str(), Some("fear" | "frightened" | "mind_affecting"))
        })) || matches!(card["type"]["type"].as_str(), Some("undead" | "construct" | "ooze" | "plant" | "vermin")) {
            self.event(json!({"actor": j, "immune": "fear"}));
            return Ok(());
        }
        if self.save(j, "will", dc, &[json!("fear")])? {
            return Ok(());
        }
        let group = format!("frightened.{i}");
        let expiry = self.s["units"][j]["turns"].as_i64().expect("checked turn count") + 1;
        let mods = self.s["units"][j]["mods"].as_array_mut().expect("checked modifiers");
        mods.retain(|m| m["group"] != group);
        mods.push(json!({"stat": "frightened_source", "value": i, "group": group, "until": "end", "expiry": expiry}));
        self.event(json!({"actor": i, "frightened": j, "expires_at_own_turn_end": expiry}));
        Ok(())
    }

    /// roster.Turn.cone_effect: aimed at the opponent, every present creature
    /// but the caster (allies too) inside the cone in turn order, one damage
    /// roll for them all, then the ordinary effect against each.
    fn cone(&mut self, i: usize, e: &Value) -> R<()> {
        // abilities.validate_type_filters: one roll covers every target.
        if e.get("by_type").is_some() {
            return unsupported("by_type on a cone");
        }
        let Some(aim) = self.other(i) else {
            return unsupported("cone without an aim");
        };
        let length = match e.get("cone") {
            Some(v) if v.is_number() => v.as_f64().unwrap_or(0.0),
            _ => return unsupported("cone length"),
        };
        let where_ = |t: &Turn, k: usize| (t.pos(k), kinds(&t.s["actors"][k]["position"]));
        let (origin, ko) = where_(self, i);
        let (target, ka) = where_(self, aim);
        let order: Vec<usize> = self.s["order"]
            .as_array()
            .map(|o| o.iter().filter_map(|x| x.as_u64().map(|x| x as usize)).collect())
            .unwrap_or_default();
        let targets: Vec<usize> = order
            .into_iter()
            .filter(|&j| {
                let (point, kp) = where_(self, j);
                j != i && self.present(j) && within_cone(origin, target, point, ko, ka, kp, length)
            })
            .collect();
        let value = match &e["value"] {
            Value::String(x) => self.effect_roll(x, e)?,
            v => self.roll_value(v)?,
        };
        let ids: Vec<Value> = targets.iter().map(|&j| json!(self.ids[j])).collect();
        self.event(json!({"actor": i, "cone": e["cone"], "damage_roll": value, "targets": ids}));
        let mut packet = e.clone();
        packet["value"] = json!(value);
        packet.as_object_mut().expect("effect record").remove("cone");
        let old = self.pair;
        for j in targets {
            self.pair = Some((i, j));
            let result = self.base_effect(i, &packet, "energy");
            if result.is_err() {
                self.pair = old;
                return result;
            }
        }
        self.pair = old;
        Ok(())
    }

    /// roster.Turn.cone_effect with shape "line" (LINE_AREA): aimed at the
    /// opponent, every present creature on the user's plane but the user,
    /// in the line and in clear line of effect, in turn order; one damage
    /// roll for them all, then the ordinary effect against each.
    fn line(&mut self, i: usize, e: &Value) -> R<()> {
        // abilities.validate_type_filters: one roll covers every target.
        if e.get("by_type").is_some() {
            return unsupported("by_type on a line");
        }
        let Some(aim) = self.other(i) else {
            return unsupported("line without an aim");
        };
        let length = match e.get("line") {
            Some(v) if v.is_number() => v.as_f64().unwrap_or(0.0),
            _ => return unsupported("line length"),
        };
        let width = match e.get("line_width") {
            None => LINE_WIDTH,
            Some(v) if v.is_number() => v.as_f64().unwrap_or(0.0),
            _ => return unsupported("line length"),
        };
        let where_ = |t: &Turn, k: usize| (t.pos(k), kinds(&t.s["actors"][k]["position"]));
        let (origin, ko) = where_(self, i);
        let (target, ka) = where_(self, aim);
        let order: Vec<usize> = self.s["order"]
            .as_array()
            .map(|o| o.iter().filter_map(|x| x.as_u64().map(|x| x as usize)).collect())
            .unwrap_or_default();
        let from = self.s["actors"][i]["position"].clone();
        let targets: Vec<usize> = order
            .into_iter()
            .filter(|&j| {
                let (point, kp) = where_(self, j);
                j != i
                    && self.present(j)
                    && self.same_plane(i, j)
                    && within_line(origin, target, point, ko, ka, kp, length, width)
                    && self.clear(&from, &self.s["actors"][j]["position"], &["solid", "barrier"])
            })
            .collect();
        let value = match &e["value"] {
            Value::String(x) => self.effect_roll(x, e)?,
            v => self.roll_value(v)?,
        };
        let ids: Vec<Value> = targets.iter().map(|&j| json!(self.ids[j])).collect();
        self.event(json!({"actor": i, "line": e["line"], "damage_roll": value, "targets": ids}));
        let mut packet = e.clone();
        packet["value"] = json!(value);
        let fields = packet.as_object_mut().expect("effect record");
        fields.remove("line");
        fields.remove("line_width");
        let old = self.pair;
        for j in targets {
            self.pair = Some((i, j));
            let result = self.base_effect(i, &packet, "energy");
            if result.is_err() {
                self.pair = old;
                return result;
            }
        }
        self.pair = old;
        Ok(())
    }

    /// abilities.Turn.characteristic: j's characteristic under its "char.<k>" modifiers.
    fn characteristic(&self, j: usize, k: &str) -> R<i64> {
        Ok(base_characteristic(&self.sheets[j]["card"], k)? + self.mod_sum(j, &format!("char.{k}")))
    }
    /// abilities.Turn.fate_left.
    fn fate_left(&self, j: usize) -> i64 {
        self.sheets[j]["card"].get("fate").and_then(Value::as_i64).unwrap_or(0) + self.mod_sum(j, "fate")
            - self.s["units"][j].get("fate_spent").and_then(Value::as_i64).unwrap_or(0)
    }
    fn spend_fate(&mut self, j: usize) -> R<i64> {
        let available = self.fate_left(j);
        if available <= 0 {
            return reject("no Fate point available");
        }
        let spent = self.s["units"][j].get("fate_spent").and_then(Value::as_i64).unwrap_or(0);
        self.s["units"][j]["fate_spent"] = json!(spent + 1);
        Ok(available - 1)
    }
    /// abilities.Turn.d100_roll: one tester's d100 test, its event fields
    /// under ``prefix``; (success, degrees, roll or None).
    #[allow(clippy::too_many_arguments)]
    /// abilities.Turn.translated: j has no 40K characteristics and answers a
    /// test of k as a d20 save.
    fn translated(&self, j: usize, k: &str) -> bool {
        let card = &self.sheets[j]["card"];
        card.get("characteristics").and_then(Value::as_object).is_none_or(|c| c.is_empty())
            && test_save(k).is_some()
            && card.get("saves").is_some()
    }

    fn testable(&self, j: usize, k: &str) -> bool {
        self.sheets[j]["card"]["characteristics"].get(k).is_some() || self.translated(j, k)
    }

    /// abilities.Turn.translated_test.
    fn translated_test(&mut self, j: usize, k: &str, modifier: i64, style: &str, event: &mut Value,
                       prefix: &str) -> R<(bool, i64)> {
        let save = test_save(k).expect("translated test of T, Ag or WP");
        let dc = TEST_SAVE_DC - (modifier * 2).div_euclid(10);
        let mark = self.events.len();
        let passed = self.save(j, save, dc, &[])?;
        let margin = self.events[mark..].iter().rev()
            .find(|e| e.get("actor") == Some(&json!(j)) && e.get("dc").is_some())
            .map_or(0, |e| e["roll"].as_i64().unwrap_or(0) + e["bonus"].as_i64().unwrap_or(0) - dc);
        let degrees = margin.abs().div_euclid(2) + i64::from(style == "plus_one");
        event[format!("{prefix}save")] = json!(save);
        event[format!("{prefix}dc")] = json!(dc);
        event[format!("{prefix}result")] = json!(if passed { "success" } else { "failure" });
        event[format!("{prefix}degrees")] = json!(degrees);
        Ok((passed, degrees))
    }

    fn d100_roll(&mut self, j: usize, k: &str, kind: Option<&str>, modifier: i64, style: &str, event: &mut Value,
                 prefix: &str, fail_on: i64) -> R<(bool, i64, Option<i64>)> {
        let aura = self.presence(j, k);
        let mob = self.mob_bonus(j, kind);
        let modifier = modifier + aura + mob;
        if aura != 0 {
            event[format!("{prefix}daemonic_presence")] = json!(aura);
        }
        if mob != 0 {
            event[format!("{prefix}mob_rule")] = json!(mob);
        }
        if self.translated(j, k) {
            let (passed, degrees) = self.translated_test(j, k, modifier, style, event, prefix)?;
            return Ok((passed, degrees, None));
        }
        let mut names = vec![k.to_string()];
        if let Some(kind) = kind {
            names.push(kind.to_string());
        }
        let total = modifier + self.mod_sum(j, "test.all")
            + names.iter().map(|n| self.mod_sum(j, &format!("test.{n}"))).sum::<i64>();
        let total = if k == "per" && kind == Some("night_visual_perception") {
            total + self.best_mod(j, "night_visual_percentile")
        } else {
            total
        };
        let value = self.characteristic(j, k)?;
        let target = value + total;
        event[format!("{prefix}characteristic")] = json!(value);
        event[format!("{prefix}target_number")] = json!(target);
        if names.iter().any(|n| self.mod_sum(j, &format!("test_pass.{n}")) > 0)
            || (kind.is_some_and(|k| ["fear", "pinning", "pinning_escape"].contains(&k)) && self.synapse(j))
        {
            event[format!("{prefix}result")] = json!("passed");
            return Ok((true, 0, None));
        }
        let mut face = self.die(100)?;
        let (mut success, mut degrees) = degrees_of(style, target, face, fail_on);
        if !success {
            let free = names.iter().any(|n| self.mod_sum(j, &format!("test_reroll.{n}")) > 0);
            if free || self.fate_left(j) > 0 {
                if !free {
                    self.spend_fate(j)?;
                }
                event[format!("{prefix}first_roll")] = json!(face);
                event[format!("{prefix}reroll")] = json!(if free { "talent" } else { "fate" });
                face = self.die(100)?;
                (success, degrees) = degrees_of(style, target, face, fail_on);
            }
        }
        event[format!("{prefix}roll")] = json!(face);
        event[format!("{prefix}result")] = json!(if success { "success" } else { "failure" });
        event[format!("{prefix}degrees")] = json!(degrees);
        Ok((success, degrees, Some(face)))
    }

    fn ffg_stun(&mut self, i: usize, j: usize, spec: &Value, damage: i64, bane: bool) -> R<()> {
        let kind = spec["kind"].as_str().expect("validated FFG Stun kind");
        let modifier = spec["modifier"].as_i64().expect("validated FFG Stun modifier");
        let mut event = json!({"actor": i, "tester": j, "test": "t", "kind": kind, "modifier": modifier});
        if kind == "concussive" && damage > 0 {
            event["prone_check_unresolved"] = json!(true);
        }
        if self.sheets[j]["card"]["effect_immunities"].as_array().is_some_and(|xs| xs.contains(&json!("stun")))
            || self.mod_sum(j, "stun_immune") > 0
            || truthy(&self.sheets[j]["card"]["stuff_of_nightmares"]) && !bane
        {
            event["result"] = json!("immune");
        } else if !self.testable(j, "t") {
            event["result"] = json!("missing Toughness");
        } else {
            let rogue_trader = kind == "psychic_scream_stun";
            let style = if rogue_trader { "tens" } else { "plus_one" };
            let (success, degrees, _) = self.d100_roll(j, "t", Some(kind), modifier, style, &mut event, "", 101)?;
            if !success {
                let rounds = degrees + i64::from(rogue_trader);
                self.apply_ffg_stun(j, rounds)?;
                event["stunned_rounds"] = json!(rounds);
            }
        }
        self.event(event);
        Ok(())
    }

    /// abilities.Turn.pin_engaged (PINNED): engaged in melee, a pinned
    /// creature escapes at the start of its turn.
    fn pin_engaged(&mut self, j: usize) -> R<()> {
        let engaged = self.enemies(j).into_iter().any(|k| self.same_plane(j, k) && self.dist(j, k) <= 5.0);
        if self.mod_sum(j, "pinned") > 0 && self.present(j) && engaged {
            self.unpin(j, json!({"actor": j, "pinned_escaped": "engaged in melee"}))?;
        }
        Ok(())
    }

    /// abilities.Turn.pin_escape (PINNED): the end-of-turn Willpower test.
    fn pin_escape(&mut self, j: usize) -> R<()> {
        if self.mod_sum(j, "pinned") <= 0 || self.done() || !self.present(j) {
            return Ok(());
        }
        if !self.testable(j, "wp") {
            return self.unpin(j, json!({"actor": j, "pinned_escaped": "no Willpower"}));
        }
        let mut event = json!({"actor": j, "tester": j, "test": "wp", "kind": "pinning_escape", "modifier": 0});
        let escaped = self.d100_roll(j, "wp", Some("pinning_escape"), 0, "tens", &mut event, "", 101)?.0;
        self.event(event);
        if escaped {
            self.unpin(j, json!({"actor": j, "pinned_escaped": "Willpower"}))?;
        }
        Ok(())
    }

    fn unpin(&mut self, j: usize, event: Value) -> R<()> {
        let mods = self.s["units"][j]["mods"].as_array().cloned().unwrap_or_default();
        let kept: Vec<Value> = mods.into_iter().filter(|m| m["stat"] != json!("pinned")).collect();
        self.s["units"][j]["mods"] = Value::Array(kept);
        self.sync_scores(j)?;
        self.event(event);
        Ok(())
    }

    /// abilities.Turn.power_field (POWER_FIELD): j's power weapon parried
    /// i's melee attack; 75% destroys a weapon without the quality.
    fn power_field(&mut self, j: usize, i: usize, e: &Value) -> R<()> {
        let Some(firing) = self.firing.clone() else {
            return Ok(());
        };
        // A follow-up strike risks the weapon it swings.
        let weapon = self.sheets[i]["rules"][&firing]["uses_weapon"].as_str()
            .map(str::to_string).unwrap_or(firing);
        let wrecked = self.s["units"][i]["wrecked"].as_array().is_some_and(|l| l.contains(&json!(weapon)));
        if truthy(&e["power_field"]) || truthy(&e["ranged"])
            || matches!(e["power_category"].as_str(), Some("natural" | "unarmed")) || wrecked
        {
            return Ok(());
        }
        let roll = self.die(100)?;
        let destroyed = roll <= 75;
        self.event(json!({"actor": j, "target": i, "power_field": weapon, "roll": roll, "destroyed": destroyed}));
        if destroyed {
            let unit = self.s["units"][i].as_object_mut().expect("validated unit");
            let list = unit.entry("wrecked").or_insert_with(|| json!([]));
            list.as_array_mut().expect("wrecked list").push(json!(weapon));
        }
        Ok(())
    }

    /// abilities.Turn.on_fire (ON_FIRE): true when the fire is out.
    fn on_fire(&mut self, j: usize) -> R<bool> {
        let mut event = json!({"actor": j, "on_fire": true});
        let has_characteristics = self.sheets[j]["card"]["characteristics"].as_object().is_some_and(|c| !c.is_empty());
        if has_characteristics {
            self.add_fatigue(j, 1, false)?;
            event["fatigue"] = self.s["units"][j]["fatigue"].clone();
        }
        if self.sheets[j]["card"]["enclosed_armour"] == json!(true) {
            event["fights_on"] = json!("enclosed armour");
            self.event(event);
            return Ok(false);
        }
        self.event(event);
        self.s["units"][j]["fire_turn"] = json!(true);
        let mut test = json!({"actor": j, "tester": j, "test": "wp", "kind": "on_fire", "modifier": 0});
        let acts = if self.testable(j, "wp") {
            let passed = self.d100_roll(j, "wp", Some("on_fire"), 0, "tens", &mut test, "", 101)?.0;
            self.event(test);
            passed
        } else {
            true
        };
        if !acts || !self.testable(j, "ag") {
            return Ok(false);
        }
        let mut put_out = json!({"actor": j, "tester": j, "test": "ag", "kind": "extinguish", "modifier": -20});
        let out = self.d100_roll(j, "ag", Some("extinguish"), -20, "tens", &mut put_out, "", 101)?.0;
        self.event(put_out);
        Ok(out)
    }

    /// abilities.Turn.toxic (TOXIC).
    fn toxic(&mut self, i: usize, j: usize, spec: &Value, damage: i64) -> R<()> {
        let scale = spec["scale"].as_i64().expect("validated toxic scale");
        let points = (damage + scale - 1).div_euclid(scale);
        let modifier = spec["per_point"].as_i64().expect("validated toxic penalty") * points;
        let mut event = json!({"actor": i, "tester": j, "test": "t", "kind": "toxic", "modifier": modifier});
        let mut failed = false;
        if self.sheets[j]["card"]["effect_immunities"].as_array().is_some_and(|xs| xs.contains(&json!("poison"))) {
            event["result"] = json!("immune");
        } else if !self.testable(j, "t") {
            event["result"] = json!("missing Toughness");
        } else {
            // abilities.Turn.toxic: an airborne toxin counts gas protection.
            let gas = if truthy(&spec["airborne"]) { self.mod_sum(j, "test.gas") } else { 0 };
            if gas != 0 {
                event["gas_protection"] = json!(gas);
            }
            failed = !self.d100_roll(j, "t", Some("toxic"), modifier + gas, "tens", &mut event, "", 101)?.0;
        }
        self.event(event);
        if failed && spec.get("soak") == Some(&json!("tb")) {
            self.effect(i, &json!({"op": "energy", "target": "other", "value": spec["value"].clone(), "kind": "impact",
                                   "ffg_hit": {"pen": 0, "location": "body", "ignore_armour": "all"}}))?;
        } else if failed {
            self.effect(i, &json!({"op": "energy", "target": "other", "value": spec["value"].clone(), "kind": "toxic"}))?;
        }
        Ok(())
    }

    /// abilities.Turn.toxic_retaliation (TOXIC_RETALIATION): i, who dealt
    /// the Toxic creature j Damage, tests Toughness or takes the value of
    /// its weapon's type, no Armour or Toughness.
    fn toxic_retaliation(&mut self, i: usize, j: usize, kind: &str) -> R<()> {
        let spec = self.sheets[j]["card"]["toxic_retaliation"].clone();
        let modifier = spec["modifier"].as_i64().unwrap_or(0);
        let mut event = json!({"actor": j, "tester": i, "test": "t", "kind": "toxic", "modifier": modifier});
        let mut failed = false;
        if self.sheets[i]["card"]["effect_immunities"].as_array().is_some_and(|xs| xs.contains(&json!("poison"))) {
            event["result"] = json!("immune");
        } else if !self.testable(i, "t") {
            event["result"] = json!("missing Toughness");
        } else {
            failed = !self.d100_roll(i, "t", Some("toxic"), modifier, "tens", &mut event, "", 101)?.0;
        }
        self.event(event);
        if failed {
            self.effect(j, &json!({"op": "energy", "target": "other", "value": spec["value"].clone(), "kind": kind}))?;
        }
        Ok(())
    }

    fn apply_ffg_stun(&mut self, j: usize, rounds: i64) -> R<()> {
        if self.mod_sum(j, "stun_resist") > 0 {
            let mut res = json!({"actor": j, "tester": j, "test": "t", "kind": "iron_jaw", "modifier": 0});
            if !self.testable(j, "t") {
                res["result"] = json!("missing Toughness");
                self.event(res);
            } else {
                let (passed, _, _) = self.d100_roll(j, "t", Some("iron_jaw"), 0, "tens", &mut res, "", 101)?;
                self.event(res);
                if passed {
                    return Ok(());
                }
            }
        }
        let current = j == self.i && self.s["stun_duration"] == json!("current");
        let expiry = self.op("mod_expiry", json!({"turns": self.s["units"][j]["turns"],
                                                 "duration": rounds, "until": "end", "own_turn": current}))?;
        let mods = self.s["units"][j]["mods"].as_array_mut().expect("validated unit modifiers");
        if let Some(previous) = mods.iter_mut().find(|m| m["group"] == json!("40k.stunned")) {
            if previous["expiry"].as_i64() < expiry.as_i64() {
                previous["expiry"] = expiry;
            }
        } else {
            mods.push(json!({"stat": "ffg_stunned", "value": 1, "group": "40k.stunned", "until": "end", "expiry": expiry}));
        }
        Ok(())
    }

    // ------------------------------------------------------------------
    // abilities 40K CRITICAL DAMAGE (owner ruling 2026-12-19: 40K creatures
    // fight on past 0 Wounds). A card with "critical_damage" {levels,
    // hp_per_level} carries levels x hp_per_level HP above its Wounds; each
    // hit below that line applies the Deathwatch Critical Effect for the
    // level, hit location and damage type.
    // ------------------------------------------------------------------

    /// abilities.Turn.forty_k_critical.
    fn forty_k_critical(&mut self, i: usize, j: usize, kind: &str, location: Option<&str>, bane: bool) -> R<()> {
        let Some(spec) = self.sheets[j]["card"].get("critical_damage").cloned() else {
            return Ok(());
        };
        let hp = self.ni(j, "hp");
        if hp <= 0 {
            return Ok(());
        }
        let levels = spec["levels"].as_i64().unwrap_or(10);
        let per = spec["hp_per_level"].as_i64().unwrap_or(1);
        let line = levels * per;
        if hp >= line {
            return Ok(());
        }
        let level = levels.min((line - hp + per - 1).div_euclid(per));
        let kind = if CRITICAL_TYPES.contains(&kind) { kind } else { "impact" };
        if spec.get("table") == Some(&json!("vehicle")) {
            // abilities VEHICLE_CRITICAL (Rites of Battle pp. 169-170): one
            // chart for every weapon; the hull takes it.
            let row = vehicle_critical_table()[(level - 1) as usize].clone();
            self.event(json!({"actor": i, "target": j, "critical_damage": level, "damage_type": kind,
                              "location": "hull", "critical_effect": row["summary"].clone()}));
            return self.critical_effect(i, j, &row, "hull");
        }
        let mut face = None;
        let location = match location.and_then(critical_location) {
            Some(l) => l,
            None => {
                let roll = self.die(100)?;
                face = Some(roll);
                let table = [("head", 10), ("arms", 30), ("body", 70), ("legs", 100)];
                let name = table.iter().find(|(_, top)| roll <= *top).map_or("legs", |(n, _)| *n);
                critical_location(name).expect("40K hit location")
            }
        };
        let row = critical_table()[kind][location][(level - 1) as usize].clone();
        let mut event = json!({"actor": i, "target": j, "critical_damage": level, "damage_type": kind,
                               "location": location, "critical_effect": row["summary"].clone()});
        if let Some(face) = face {
            event["location_d100"] = json!(face);
        }
        if truthy(&self.sheets[j]["card"]["stuff_of_nightmares"]) && !bane {
            // abilities STUFF_OF_NIGHTMARES: only a killing result counts.
            let dies = truthy(&row["dies"]);
            event["nightmare_ignored"] = json!(!dies);
            self.event(event);
            if dies {
                self.set_nat(j, "hp", json!(0));
                self.event(json!({"actor": j, "critical_death": true}));
            }
            return Ok(());
        }
        self.event(event);
        self.critical_effect(i, j, &row, location)
    }

    /// abilities.Turn.critical_effect: one Critical Effect row, its fields
    /// in a fixed order.
    fn critical_effect(&mut self, i: usize, j: usize, row: &Value, location: &str) -> R<()> {
        if let Some(spec) = row.get("explodes") {
            // Explodes (Rites of Battle p. 170): Explosive Damage to anyone
            // within the radius, after armour (DR).
            let radius = self.critical_roll(&spec["radius"])?;
            let reach = if self.same_plane(j, i) { self.dist(j, i) } else { f64::INFINITY };
            if self.present(i) && i != j && reach <= radius as f64 * 3.28 {
                let rolled = CRITICAL_DAMAGE_SCALE * self.critical_roll(&spec["damage"])?;
                let dealt = (rolled - self.dr(i)?).max(0);
                self.event(json!({"actor": j, "explodes_m": radius, "target": i, "rolled": rolled, "damage": dealt}));
                if dealt != 0 {
                    let hp = self.op("damage", json!({"hp": self.ni(i, "hp"), "amount": dealt}))?;
                    self.set_nat(i, "hp", hp);
                    self.forty_k_critical(j, i, "explosive", None, false)?;
                    self.survive(i)?;
                }
            } else {
                self.event(json!({"actor": j, "explodes_m": radius}));
            }
        }
        if row["dies"] == json!(true) {
            self.set_nat(j, "hp", json!(0));
            self.event(json!({"actor": j, "critical_death": true}));
            return Ok(());
        }
        if let Some(spec) = row.get("test") {
            let stat = spec["stat"].as_str().unwrap_or("t").to_string();
            let modifier = spec["modifier"].as_i64().unwrap_or(0);
            let mut event = json!({"actor": i, "tester": j, "test": stat, "kind": "critical_effect",
                                   "modifier": modifier});
            let passed = if self.testable(j, &stat) {
                self.d100_roll(j, &stat, Some("critical_effect"), modifier, "tens", &mut event, "", 101)?.0
            } else {
                event["result"] = json!(format!("missing {stat}"));
                true
            };
            self.event(event);
            if let Some(branch) = spec.get(if passed { "pass" } else { "fail" }).filter(|b| truthy(b)) {
                let mut branch = branch.clone();
                branch["summary"] = json!("");
                self.critical_effect(i, j, &branch, location)?;
                if self.ni(j, "hp") <= 0 {
                    return Ok(());
                }
            }
        }
        let armour = self.sheets[j]["card"].get("armour").cloned();
        let at = critical_armour(location);
        let mut points = 0;
        if let Some(armour) = &armour {
            let p = &armour["points"];
            points = if p.is_object() { p[at].as_i64().unwrap_or(0) } else { p.as_i64().unwrap_or(0) };
            points = (points - self.mod_sum(j, &format!("ap_loss.{at}"))).max(0);
        }
        for key in ["unarmoured", "armoured"] {
            if let Some(sub) = row.get(key) {
                if (points == 0) == (key == "unarmoured") {
                    let mut sub = sub.clone();
                    sub["summary"] = json!("");
                    self.critical_effect(i, j, &sub, location)?;
                }
            }
        }
        if let (Some(spec), Some(_)) = (row.get("armour_loss"), &armour) {
            let loss = if spec == "all" {
                points
            } else if spec == "half" {
                points - points.div_euclid(2)
            } else {
                points.min(spec.as_i64().unwrap_or(0))
            };
            if loss != 0 {
                self.critical_mod(j, &format!("ap_loss.{at}"), loss, &json!("fight"))?;
                self.event(json!({"actor": j, "armour_lost": loss, "location": location}));
            }
        }
        if let Some(n) = row.get("stunned") {
            let rounds = self.critical_roll(n)?;
            self.apply_ffg_stun(j, rounds)?;
            self.event(json!({"actor": j, "critical_stunned": rounds}));
        }
        if let Some(n) = row.get("knockback") {
            let metres = self.critical_roll(n)?;
            self.event(json!({"actor": j, "knocked_back_m": metres}));
            self.displace_ground(i, j, (3 * metres) as f64, json!({"critical_knockback": metres}))?;
            if let Some(per) = row.get("fatigue_per_metre").and_then(Value::as_i64) {
                self.add_fatigue(j, metres * per, true)?;
            }
        }
        if let Some(n) = row.get("fatigue") {
            let n = self.critical_roll(n)?;
            self.add_fatigue(j, n, true)?;
        }
        // abilities BLOOD FOR THE BLOOD GOD: "gore" ignores Blood Loss and
        // blood in the eyes; "damage" also being knocked down and Weapon
        // Skill penalties.
        let khorne = self.sheets[j]["card"]["blood_for_the_blood_god"].as_str().map(str::to_string);
        let damage_only = khorne.as_deref() == Some("damage");
        if truthy(&row["prone"]) && damage_only {
            self.event(json!({"actor": j, "khorne_ignores": "being knocked down"}));
        } else if truthy(&row["prone"]) {
            self.s["units"][j]["prone"] = json!(true);
            self.event(json!({"actor": j, "knocked_prone": true}));
        }
        if truthy(&row["drop_weapon"]) {
            // It drops what it holds; picking it up again takes its next turn.
            self.critical_mod(j, "weapon_dropped", 1, &json!(1))?;
            self.event(json!({"actor": j, "drops_weapon": true}));
        }
        if let Some(n) = row.get("arm_useless") {
            let rounds = self.critical_mod(j, "arm_useless", 1, n)?;
            self.event(json!({"actor": j, "arm_useless": rounds}));
        }
        let speed = self.sheets[j]["card"].get("speed").and_then(Value::as_i64).unwrap_or(30);
        if let Some(n) = row.get("leg_useless") {
            // A lost leg: movement halved and no Dodge (DEATHWATCH core p. 260).
            let rounds = self.critical_mod(j, "speed", -speed.div_euclid(2), n)?;
            let dodge = self.sheets[j]["card"].get("dodge").and_then(Value::as_i64).unwrap_or(0);
            self.critical_mod(j, "dodge", -dodge, &rounds)?;
            self.event(json!({"actor": j, "leg_useless": rounds}));
        }
        if let Some(n) = row.get("immobile") {
            // Staggered: the pilot cannot drive.
            let now = self.speed_now(j);
            let rounds = self.critical_mod(j, "speed", -now, n)?;
            self.event(json!({"actor": j, "immobile": rounds}));
        }
        if let Some(n) = row.get("speed_loss") {
            // Drive Damaged: Tactical Speed lost for the fight; 0 is immobile.
            let metres = self.critical_roll(n)?;
            let loss = self.speed_now(j).min((metres as f64 * 3.28 / 5.0).round_ties_even() as i64 * 5);
            self.critical_mod(j, "speed", -loss, &json!("fight"))?;
            let left = self.speed_now(j);
            self.event(json!({"actor": j, "speed_lost_m": metres, "speed_left": left}));
        }
        if let Some(spec) = row.get("weapon_destroyed") {
            self.weapon_destroyed(j, spec["cook_off"].as_i64().unwrap_or(0))?;
            if self.ni(j, "hp") <= 0 {
                return Ok(());
            }
        }
        if let (Some(n), None) = (row.get("speed_half"), row.get("leg_useless")) {
            let rounds = self.critical_mod(j, "speed", -speed.div_euclid(2), n)?;
            self.event(json!({"actor": j, "speed_halved": rounds}));
        }
        if let Some(n) = row.get("blinded") {
            let rounds = self.critical_mod(j, "blinded", 1, n)?;
            self.event(json!({"actor": j, "blinded": rounds}));
        }
        if let Some(n) = row.get("half_actions") {
            let rounds = self.critical_mod(j, "half_actions", 1, n)?;
            self.event(json!({"actor": j, "half_actions": rounds}));
        }
        // The table lists characteristics in abilities.CHARACTERISTICS order,
        // the order the reference walks them.
        for k in CHARACTERISTICS {
            if let Some(n) = row["characteristic_damage"].get(k) {
                if self.testable(j, k) {
                    let lost = self.critical_roll(n)?;
                    self.critical_mod(j, &format!("char.{k}"), -lost, &json!("fight"))?;
                    self.event(json!({"actor": j, "critical_characteristic": k, "lost": lost}));
                }
            }
        }
        for k in CHARACTERISTICS {
            if let Some(n) = row["characteristic_halved"].get(k) {
                if k == "ws" && damage_only {
                    self.event(json!({"actor": j, "khorne_ignores": "Weapon Skill halved"}));
                } else if self.testable(j, k) {
                    let value = self.characteristic(j, k)?;
                    let rounds = self.critical_mod(j, &format!("char.{k}"), -(value - value.div_euclid(2)), n)?;
                    self.event(json!({"actor": j, "critical_characteristic": k, "halved": rounds}));
                }
            }
        }
        for k in CHARACTERISTICS {
            if let Some(spec) = row["characteristic_mod"].get(k) {
                if self.testable(j, k) {
                    let value = spec["value"].as_i64().unwrap_or(0);
                    let rounds = self.critical_mod(j, &format!("char.{k}"), value, &spec["rounds"])?;
                    self.event(json!({"actor": j, "critical_characteristic": k, "changed": value, "rounds": rounds}));
                }
            }
        }
        if row.get("test_penalty").is_some() && khorne.is_some() && truthy(&row["gore"]) {
            self.event(json!({"actor": j, "khorne_ignores": "blood in the eyes"}));
        } else if let Some(spec) = row.get("test_penalty") {
            let value = spec["value"].as_i64().unwrap_or(0);
            let mut tests = spec["tests"].as_str().unwrap_or("all").to_string();
            let rounds = if tests == "ws_bs" && damage_only {
                tests = "bs".into();
                self.critical_mod(j, "accuracy.ranged", test_modifier_d20(value), &spec["rounds"])?
            } else if tests == "ws_bs" {
                self.critical_mod(j, "accuracy", test_modifier_d20(value), &spec["rounds"])?
            } else {
                self.critical_mod(j, &format!("test.{tests}"), value, &spec["rounds"])?
            };
            self.event(json!({"actor": j, "test_penalty": value, "tests": tests, "rounds": rounds}));
        }
        if truthy(&row["bleeding"]) && khorne.is_some() {
            self.event(json!({"actor": j, "khorne_ignores": "Blood Loss"}));
        } else if truthy(&row["bleeding"]) && self.mod_sum(j, "blood_loss") <= 0 {
            self.critical_mod(j, "blood_loss", 1, &json!("fight"))?;
            self.event(json!({"actor": j, "blood_loss": true}));
        }
        if let Some(n) = row.get("death_chance").and_then(Value::as_i64) {
            self.critical_mod(j, "death_chance", n, &json!("fight"))?;
        }
        if let Some(spec) = row.get("wound_chance") {
            self.s["units"][j]["wound_chance"] = json!({"percent": spec["percent"], "dice": spec["dice"],
                                                       "damage": spec["damage"]});
        }
        if truthy(&row["catch_fire"]) {
            let old = self.pair;
            self.pair = Some((i, j));
            let result = self.effect(i, &json!({"op": "dot", "target": "other",
                                                "value": format!("{CRITICAL_DAMAGE_SCALE}d10"),
                                                "kind": "fire", "burning": true, "group": "on_fire"}));
            self.pair = old;
            result?;
        }
        Ok(())
    }

    /// abilities.Turn.speed_now.
    fn speed_now(&self, j: usize) -> i64 {
        (self.sheets[j]["card"].get("speed").and_then(Value::as_i64).unwrap_or(30) + self.mod_sum(j, "speed")).max(0)
    }

    /// abilities.Turn.weapon_destroyed (Rites of Battle p. 170): a random
    /// weapon of j's is wrecked; on d100 <= cook_off its ammunition cooks
    /// off, its own damage halved against j, after DR less its Penetration.
    fn weapon_destroyed(&mut self, j: usize, cook_off: i64) -> R<()> {
        // The reference picks among the weapons sorted by name.
        let wrecked = self.s["units"][j]["wrecked"].as_array().cloned().unwrap_or_default();
        let is_weapon = |r: &Value| {
            r["time"] == json!("main") && r["effects"].as_array().is_some_and(|l| l.iter().any(|e| e["op"] == json!("profile")))
        };
        let mut ordered: Vec<String> = self.policy_all(j).into_iter().filter(|n| is_weapon(self.rule(j, n))).collect();
        ordered.sort();
        ordered.dedup();
        let weapons: Vec<String> = ordered.into_iter().filter(|n| !wrecked.contains(&json!(n))).collect();
        if weapons.is_empty() {
            self.event(json!({"actor": j, "weapon_destroyed": null}));
            return Ok(());
        }
        let name = weapons[(self.die(weapons.len() as i64)? - 1) as usize].clone();
        {
            let unit = self.s["units"][j].as_object_mut().expect("validated unit");
            let list = unit.entry("wrecked").or_insert_with(|| json!([]));
            list.as_array_mut().expect("wrecked list").push(json!(name));
        }
        let roll = self.die(100)?;
        if roll > cook_off {
            self.event(json!({"actor": j, "weapon_destroyed": name, "cook_off_d100": roll}));
            return Ok(());
        }
        let e = self.rule(j, &name)["effects"].as_array().and_then(|l| l.iter().find(|e| e["op"] == json!("profile")))
            .cloned().expect("a weapon profile");
        let dice = e["dice"].as_str().unwrap_or("");
        let Some((count, rest)) = dice.split_once('d') else {
            return unsupported(format!("cook-off dice {dice}"));
        };
        let split = rest.find(['+', '-']).unwrap_or(rest.len());
        let (faces, plus) = rest.split_at(split);
        let (Ok(count), Ok(faces)) = (count.parse::<i64>(), faces.parse::<i64>()) else {
            return unsupported(format!("cook-off dice {dice}"));
        };
        let plus = if plus.is_empty() { 0 } else { plus.parse::<i64>().unwrap_or(0) };
        let mut rolled = 0;
        for _ in 0..count {
            rolled += self.die(faces)?;
        }
        rolled += plus + e.get("bonus").and_then(Value::as_i64).unwrap_or(0);
        let pen = e.get("pen").and_then(Value::as_i64).unwrap_or(0);
        let dealt = (rolled.div_euclid(2) - (self.ni(j, "dr") - pen).max(0)).max(0);
        self.event(json!({"actor": j, "weapon_destroyed": name, "cook_off_d100": roll,
                          "cook_off": rolled.div_euclid(2), "damage": dealt}));
        if dealt != 0 {
            let hp = self.op("damage", json!({"hp": self.ni(j, "hp"), "amount": dealt}))?;
            self.set_nat(j, "hp", hp);
            let kind = e.get("damage_type").and_then(Value::as_str).unwrap_or("explosive").to_string();
            self.forty_k_critical(j, j, &kind, None, false)?;
            self.survive(j)?;
        }
        Ok(())
    }

    /// abilities.Turn.critical_roll: an int, or "XdY" rolled.
    fn critical_roll(&mut self, n: &Value) -> R<i64> {
        if let Some(n) = n.as_i64() {
            return Ok(n);
        }
        let text = n.as_str().unwrap_or("");
        if let Ok(fixed) = text.trim().parse::<i64>() {
            // A fixed duration written as text ("1").
            return Ok(fixed);
        }
        let Some((count, faces)) = text.split_once('d') else {
            // The reference's tuple unpacking refuses a bare number.
            return unsupported(format!("critical roll {text}"));
        };
        let (Ok(count), Ok(faces)) = (count.trim().parse::<i64>(), faces.trim().parse::<i64>()) else {
            return unsupported(format!("critical roll {text}"));
        };
        let mut total = 0;
        for _ in 0..count {
            total += self.die(faces)?;
        }
        Ok(total)
    }

    /// abilities.Turn.critical_mod: a "40k.critical" modifier for the fight
    /// or for rolled rounds; the rounds ("fight" or the number).
    fn critical_mod(&mut self, j: usize, stat: &str, value: i64, rounds: &Value) -> R<Value> {
        let out = if rounds == "fight" {
            if let Some(mods) = self.s["units"][j]["mods"].as_array_mut() {
                mods.push(json!({"stat": stat, "value": value, "group": "40k.critical",
                                 "until": "encounter", "expiry": 0}));
            }
            json!("fight")
        } else {
            let rounds = self.critical_roll(rounds)?;
            let expiry = self.op("mod_expiry", json!({"turns": self.s["units"][j]["turns"],
                                                     "duration": rounds, "until": "end", "own_turn": j == self.i}))?;
            if let Some(mods) = self.s["units"][j]["mods"].as_array_mut() {
                mods.push(json!({"stat": stat, "value": value, "group": "40k.critical",
                                 "until": "end", "expiry": expiry}));
            }
            json!(rounds)
        };
        self.sync_scores(j)?;
        Ok(out)
    }

    /// abilities.Turn.add_fatigue: 40K Fatigue (DEATHWATCH core p. 251).
    fn add_fatigue(&mut self, j: usize, n: i64, report: bool) -> R<()> {
        if n <= 0 {
            return Ok(());
        }
        let fatigue = self.s["units"][j]["fatigue"].as_i64().unwrap_or(0) + n;
        self.s["units"][j]["fatigue"] = json!(fatigue);
        if report {
            self.event(json!({"actor": j, "fatigue_gained": n, "fatigue": fatigue}));
        }
        if !self.sheets[j]["card"]["characteristics"].as_object().is_some_and(|c| !c.is_empty()) {
            return Ok(());
        }
        let mods = self.s["units"][j]["mods"].as_array_mut().expect("validated unit modifiers");
        if !mods.iter().any(|m| m["group"] == json!("40k.fatigue")) {
            for (stat, value) in [("test.all", -10), ("accuracy", test_modifier_d20(-10))] {
                mods.push(json!({"stat": stat, "value": value, "group": "40k.fatigue",
                                 "until": "encounter", "expiry": 0}));
            }
        }
        if self.testable(j, "t") {
            self.characteristic(j, "t")?;
            if fatigue > self.toughness_bonus(j)? && self.s["units"][j]["conceded"] != json!(true) {
                self.s["units"][j]["conceded"] = json!(true);
                self.event(json!({"actor": j, "unconscious": "fatigue", "fatigue": fatigue}));
            }
        }
        Ok(())
    }

    /// abilities.Turn.toughness_bonus.
    fn toughness_bonus(&self, j: usize) -> R<i64> {
        let times = self.sheets[j]["card"]["unnatural_multipliers"]["t"].as_i64().unwrap_or(1);
        Ok(self.characteristic(j, "t")?.div_euclid(10) * times)
    }

    /// abilities.Turn.fear_upkeep: 40K Fear at the start of j's turn (Snap
    /// Out of It, then the Fear Test against the most fearsome foe, or the
    /// Battle-Brother's -10 per degree). Each roll faces the Fear source
    /// (roster.Turn.pair), so a creature without characteristics saves
    /// against it.
    fn fear_upkeep(&mut self, j: usize) -> R<()> {
        let prior = self.pair;
        let out = self.fear_tests(j);
        self.pair = prior;
        out
    }

    /// abilities.Turn.warp_upkeep: 40K Warp Instability, at the end of each
    /// step (whoever lost hit points took Damage; another creature's loss in
    /// i's step is Damage i dealt).
    fn warp_upkeep(&mut self, i: usize, hp_start: &[i64]) -> R<()> {
        let lost: Vec<usize> = (0..hp_start.len()).filter(|&k| self.ni(k, "hp") < hp_start[k]).collect();
        let has = |t: &Self, k: usize| t.s["units"][k].get("warp_pending").is_some();
        if has(self, i) && lost.iter().any(|&k| k != i) {
            if let Some(u) = self.s["units"][i].as_object_mut() {
                u.remove("warp_pending");
            }
        }
        let spec = self.sheets[i]["card"]["warp_instability"].clone();
        let turns = self.s["units"][i]["turns"].as_i64().unwrap_or(0);
        if truthy(&spec) && self.s["units"][i]["warp_pending"].as_i64().unwrap_or(turns) < turns {
            if let Some(u) = self.s["units"][i].as_object_mut() {
                u.remove("warp_pending");
            }
            if self.present(i) && !self.done() {
                self.warp_test(i, &spec)?;
            }
        }
        for &k in &lost {
            if truthy(&self.sheets[k]["card"]["warp_instability"]) && !has(self, k) && self.present(k) {
                self.s["units"][k]["warp_pending"] = self.s["units"][k]["turns"].clone();
            }
        }
        for &k in &lost {
            self.bestial_test(k, "injured")?;
        }
        Ok(())
    }

    /// abilities.Turn.presence: the worst Daemonic Presence penalty j
    /// stands in for a k test.
    fn presence(&self, j: usize, k: &str) -> i64 {
        let mut worst = 0;
        let units = self.s["units"].as_array().map_or(0, Vec::len);
        for s in 0..units {
            let p = &self.sheets[s]["card"]["daemonic_presence"];
            if !p.is_object() || s == j || !p["tests"].as_array().is_some_and(|t| t.contains(&json!(k)))
                || !self.present(s)
                || truthy(&p["enemies"]) && !self.enemies(s).contains(&j)
            {
                continue;
            }
            if let Some(range) = p["range_ft"].as_f64() {
                let reach = if self.same_plane(j, s) { self.dist(j, s) } else { f64::INFINITY };
                if reach > range {
                    continue;
                }
            }
            worst = worst.min(p["modifier"].as_i64().unwrap_or(0));
        }
        worst
    }

    /// abilities.Turn.mob_bonus: 40K Mob Rule, +10 a Fear or Pinning test for
    /// every other allied creature of j's kin within 10 m.
    fn mob_bonus(&self, j: usize, kind: Option<&str>) -> i64 {
        let spec = &self.sheets[j]["card"]["mob_rule"];
        if !spec.is_object() || !kind.is_some_and(|k| ["fear", "snap_out", "pinning", "pinning_escape"].contains(&k)) {
            return 0;
        }
        let foes = self.enemies(j);
        let range = spec["range_ft"].as_f64().unwrap_or(0.0);
        let units = self.s["units"].as_array().map_or(0, Vec::len);
        let count = (0..units)
            .filter(|&s| {
                s != j && !foes.contains(&s) && self.present(s)
                    && self.sheets[s]["card"]["mob_rule"]["kin"] == spec["kin"]
                    && self.same_plane(j, s) && self.dist(j, s) <= range
            })
            .count() as i64;
        spec["bonus"].as_i64().unwrap_or(0) * count
    }

    /// abilities.Turn.bestial_test: 40K Bestial, a Willpower Test when
    /// frightened or injured; failed, it flees, out of the fight.
    /// abilities.Turn.pain_scan (POWER THROUGH PAIN): one Pain Token for each
    /// holder near a living creature hurt since the mark; eight buy a Fate
    /// Point. Returns the next mark.
    /// abilities INCORPOREAL: card "incorporeal" ("always" or "phase"); a
    /// phasing creature is solid while its unit holds "solid".
    fn insubstantial(&self, k: usize) -> bool {
        truthy(&self.sheets[k]["card"]["incorporeal"]) && !truthy(&self.s["units"][k]["solid"])
    }
    fn passes_through(&self, i: usize, j: usize, e: &Value) -> Option<&'static str> {
        let ci = &self.sheets[i]["card"];
        if self.insubstantial(j)
            && !(truthy(&ci["incorporeal"]) || truthy(&ci["warp_creature"]) || truthy(&e["force_weapon"])
                || truthy(&e["ffg_hit"]["psychic"]))
        {
            return Some("insubstantial target");
        }
        if self.insubstantial(i) && !self.insubstantial(j) && !truthy(&e["material"]) {
            return Some("insubstantial attacker");
        }
        None
    }
    /// abilities PHASE: a foe within reach of a main-action profile.
    fn phase_reach(&self, i: usize) -> bool {
        let Some(j) = self.other(i) else { return false };
        if !self.present(j) || self.ni(j, "hp") <= 0 {
            return false;
        }
        let distance = self.distance(i);
        let reach = self.reach(i);
        let Some(rules) = self.sheets[i]["rules"].as_object() else { return false };
        rules.values().filter(|a| a["time"] == json!("main")).any(|a| {
            a["effects"].as_array().is_some_and(|l| l.iter().any(|e| {
                e["op"] == json!("profile") && !truthy(&e["material"]) && distance <= if truthy(&e["ranged"]) {
                    e["max_range"].as_f64().unwrap_or(f64::INFINITY)
                } else {
                    reach
                }
            }))
        })
    }
    /// abilities.Turn.phase_hover: Black Crusade's Hoverer (6) holds only
    /// while insubstantial.
    fn phase_hover(&mut self, i: usize, solid: bool) {
        let u = &mut self.s["units"][i];
        if solid {
            let kept: Vec<Value> = u["mods"].as_array().map(|l| {
                l.iter().filter(|m| m["group"] == json!("incorporeal.hover")).cloned().collect()
            }).unwrap_or_default();
            if !kept.is_empty() {
                u["hover_mods"] = json!(kept);
                if let Some(l) = u["mods"].as_array_mut() {
                    l.retain(|m| m["group"] != json!("incorporeal.hover"));
                }
            }
        } else if let Some(kept) = u.as_object_mut().and_then(|o| o.remove("hover_mods")) {
            if let (Some(l), Some(k)) = (u["mods"].as_array_mut(), kept.as_array()) {
                l.extend(k.iter().cloned());
            }
        }
    }
    fn phase_start(&mut self, i: usize) {
        if self.sheets[i]["card"]["incorporeal"] != json!("phase") || truthy(&self.s["units"][i]["solid"])
            || self.moved || self.disabled(i) || !self.phase_reach(i)
        {
            return;
        }
        self.s["units"][i]["solid"] = json!(true);
        self.s["units"][i]["phased"] = json!(true);
        self.phase_hover(i, true);
        self.event(json!({"actor": i, "phase": "solid"}));
    }
    fn phase_end(&mut self, i: usize) {
        if self.sheets[i]["card"]["incorporeal"] != json!("phase") {
            return;
        }
        let phased = self.s["units"][i].as_object_mut().and_then(|o| o.remove("phased")).is_some();
        if phased || !truthy(&self.s["units"][i]["solid"]) {
            return;
        }
        let full = self.events.iter().any(|e| {
            e["actor"] == json!(i) && e["time"] == json!("main")
                && e["ability"].as_str().is_some_and(|n| truthy(&self.rule(i, n)["full_round"]))
        });
        if self.moved || self.disabled(i) || full {
            return;
        }
        if let Some(o) = self.s["units"][i].as_object_mut() {
            o.remove("solid");
        }
        self.phase_hover(i, false);
        self.event(json!({"actor": i, "phase": "insubstantial"}));
    }
    fn pain_scan(&mut self, mark: &(usize, Vec<i64>)) -> R<(usize, Vec<i64>)> {
        let (start, hp) = mark;
        let mut hurt = std::collections::BTreeSet::new();
        for e in &self.events[*start..] {
            if let Some(t) = e.get("critical_damage").and(e.get("target")).and_then(Value::as_u64) {
                hurt.insert(t as usize);
            }
            if e.get("critical_stunned").is_some() || e.get("blood_loss").is_some() {
                if let Some(a) = e["actor"].as_u64() {
                    hurt.insert(a as usize);
                }
            }
            let failed_test = matches!(e.get("kind").and_then(Value::as_str), Some("fear" | "pinning"))
                && e.get("result") == Some(&json!("failure"));
            if e.get("stunned_rounds").is_some() || failed_test {
                if let Some(t) = e.get("tester").and_then(Value::as_u64) {
                    hurt.insert(t as usize);
                }
            }
        }
        for (k, &was) in hp.iter().enumerate() {
            if was > 0 && self.ni(k, "hp") <= 0 {
                hurt.insert(k);
            }
        }
        let hurt: Vec<usize> = hurt.into_iter()
            .filter(|&k| living(&self.sheets[k]["card"]) && !truthy(&self.sheets[k]["card"]["non_living"]))
            .collect();
        for h in 0..self.ids.len() {
            let spec = &self.sheets[h]["card"]["power_through_pain"];
            if !spec.is_object() || !self.present(h) {
                continue;
            }
            let range = spec["range_ft"].as_f64().unwrap_or(0.0);
            if !hurt.iter().any(|&k| k != h && self.same_plane(h, k) && self.dist(h, k) <= range) {
                continue;
            }
            let tokens = self.s["units"][h]["pain_tokens"].as_i64().unwrap_or(0) + 1;
            self.s["units"][h]["pain_tokens"] = json!(tokens);
            self.event(json!({"actor": h, "pain_tokens": tokens}));
            if tokens >= 8 {
                self.s["units"][h]["pain_tokens"] = json!(tokens - 8);
                let fate = self.s["units"][h]["pain_fate"].as_i64().unwrap_or(0) + 1;
                self.s["units"][h]["pain_fate"] = json!(fate);
                if let Some(mods) = self.s["units"][h]["mods"].as_array_mut() {
                    mods.retain(|m| m["group"] != "pain.fate");
                    mods.push(json!({"stat": "fate", "value": fate, "group": "pain.fate", "until": "encounter",
                                     "expiry": 0}));
                }
                self.event(json!({"actor": h, "pain_fate": fate}));
            }
        }
        Ok((self.events.len(), (0..hp.len()).map(|k| self.ni(k, "hp")).collect()))
    }

    /// abilities.Turn.synapse: a Tyranid within range of another present,
    /// non-hostile Synapse Creature.
    fn synapse(&self, j: usize) -> bool {
        if !truthy(&self.sheets[j]["card"]["tyranid"]) {
            return false;
        }
        let foes = self.enemies(j);
        let units = self.s["units"].as_array().map_or(0, Vec::len);
        (0..units).any(|s| {
            let synapse = &self.sheets[s]["card"]["synapse"];
            s != j && !foes.contains(&s) && self.present(s) && synapse.is_object()
                && self.same_plane(j, s)
                && self.dist(j, s) <= synapse["range_ft"].as_f64().unwrap_or(0.0)
        })
    }

    /// abilities.Turn.instinct_upkeep (INSTINCTIVE BEHAVIOUR).
    fn instinct_upkeep(&mut self, j: usize) -> R<()> {
        let Some(instinct) = self.sheets[j]["card"]["instinct"].as_str().map(str::to_string) else {
            return Ok(());
        };
        if !self.present(j) || self.done() {
            return Ok(());
        }
        let frenzied = self.s["units"][j]["mods"].as_array()
            .is_some_and(|ms| ms.iter().any(|m| m["group"] == "instinct.feed"));
        if self.synapse(j) {
            if frenzied {
                if let Some(mods) = self.s["units"][j]["mods"].as_array_mut() {
                    mods.retain(|m| m["group"] != "instinct.feed");
                }
                self.sync_scores(j)?;
                self.event(json!({"actor": j, "instinct": instinct, "synapse": true}));
            }
            return Ok(());
        }
        if instinct == "lurk" {
            self.s["units"][j]["conceded"] = json!(true);
            self.event(json!({"actor": j, "instinct": "lurk", "flees": true}));
        } else if !frenzied {
            let have = self.sheets[j]["card"]["characteristics"].clone();
            if let Some(mods) = self.s["units"][j]["mods"].as_array_mut() {
                for (stat, v) in [("accuracy.melee", 2), ("char.ws", 10), ("char.s", 10), ("char.t", 10),
                                  ("char.wp", 10), ("accuracy.ranged", -4), ("char.bs", -20), ("char.int", -20),
                                  ("frenzied_no_parry", 1), ("test_pass.fear", 1), ("test_pass.pinning", 1),
                                  ("test_pass.pinning_escape", 1), ("stun_immune", 1)] {
                    // A characteristic the creature lacks stays absent.
                    if let Some(k) = stat.strip_prefix("char.") {
                        if !have[k].is_i64() {
                            continue;
                        }
                    }
                    mods.push(json!({"stat": stat, "value": v, "group": "instinct.feed", "until": "encounter",
                                     "expiry": 0}));
                }
            }
            self.sync_scores(j)?;
            self.event(json!({"actor": j, "instinct": "feed", "frenzied": true}));
        }
        Ok(())
    }

    fn bestial_test(&mut self, j: usize, why: &str) -> R<()> {
        if !truthy(&self.sheets[j]["card"]["bestial"]) || !self.present(j) || self.done() {
            return Ok(());
        }
        let mut event = json!({"actor": j, "tester": j, "test": "wp", "kind": "bestial", "modifier": 0,
                               "bestial": why});
        if !self.testable(j, "wp") {
            event["result"] = json!("missing wp");
            self.event(event);
            return Ok(());
        }
        let (passed, _, _) = self.d100_roll(j, "wp", Some("bestial"), 0, "tens", &mut event, "", 101)?;
        self.event(event);
        if !passed {
            self.s["units"][j]["conceded"] = json!(true);
            self.event(json!({"actor": j, "flees": true}));
        }
        Ok(())
    }

    /// abilities.Turn.warp_test.
    fn warp_test(&mut self, i: usize, spec: &Value) -> R<()> {
        let mut event = json!({"actor": i, "tester": i, "test": "wp", "kind": "warp_instability", "modifier": 0});
        if !self.testable(i, "wp") {
            event["result"] = json!("missing wp");
            self.event(event);
            return Ok(());
        }
        let (passed, degrees, _) = self.d100_roll(i, "wp", Some("warp_instability"), 0, "tens", &mut event, "", 101)?;
        self.event(event);
        if passed {
            return Ok(());
        }
        let wounds = self.critical_roll(&spec["dice"])? + degrees;
        let card = &self.sheets[i]["card"];
        let hp = wounds * card["damage_scale"].as_i64().unwrap_or(1);
        let crit = &card["critical_damage"];
        let line = crit["levels"].as_i64().unwrap_or(0) * crit["hp_per_level"].as_i64().unwrap_or(0);
        let now = self.ni(i, "hp");
        if hp >= now - line {
            self.set_nat(i, "hp", json!(0));
            self.event(json!({"actor": i, "warp_banished": wounds}));
        } else {
            self.set_nat(i, "hp", json!(now - hp));
            self.event(json!({"actor": i, "warp_damage": wounds, "damage": hp, "hp": now - hp}));
        }
        Ok(())
    }

    /// abilities.Turn.snap_out: Snap Out of It at the start of j's turn,
    /// before it is known whether j can act.
    fn snap_out(&mut self, j: usize) -> R<()> {
        let snapping = self.present(j) && !self.done()
            && self.s["units"][j].get("shock_turn") != Some(&self.s["units"][j]["turns"])
            && self.s["units"][j]["mods"].as_array().into_iter().flatten()
                .any(|m| m["group"] == "40k.shock.snap");
        if !snapping {
            return Ok(());
        }
        let prior = self.pair;
        let out = self.snap_out_test(j);
        self.pair = prior;
        out
    }

    fn snap_out_test(&mut self, j: usize) -> R<()> {
        let mut event = json!({"actor": j, "tester": j, "test": "wp", "kind": "snap_out", "modifier": 0});
        let source = self.s["units"][j]["shock_source"].as_u64().map_or(j, |s| s as usize);
        self.pair = Some((j, source));
        let passed = !self.testable(j, "wp")
            || self.d100_roll(j, "wp", Some("snap_out"), 0, "tens", &mut event, "", 101)?.0;
        self.event(event);
        if passed {
            if let Some(mods) = self.s["units"][j]["mods"].as_array_mut() {
                mods.retain(|m| m["group"] != "40k.shock.snap");
            }
            self.sync_scores(j)?;
            let after = self.s["units"][j].as_object_mut().and_then(|u| u.remove("shock_after"));
            if let Some(after) = after.filter(truthy) {
                self.shock_row(j, source, &after)?;
            }
        }
        Ok(())
    }

    /// abilities.Turn.fear_tests.
    fn fear_tests(&mut self, j: usize) -> R<()> {
        if !self.present(j) || self.done() {
            return Ok(());
        }
        let sources: Vec<usize> = self.enemies(j).into_iter()
            .filter(|&k| self.present(k) && truthy(&self.sheets[k]["card"]["fear"]) && !self.nb(k, "incapacitated")
                && self.sees(j, k))
            .collect();
        let fear = |t: &Self, k: usize| t.sheets[k]["card"]["fear"].as_i64().unwrap_or(0);
        let rating = sources.iter().map(|&k| fear(self, k)).max().unwrap_or(0);
        let faced = self.s["units"][j]["fear_faced"].as_i64().unwrap_or(0);
        if truthy(&self.sheets[j]["card"]["battle_brother"]) {
            if let Some(mods) = self.s["units"][j]["mods"].as_array_mut() {
                mods.retain(|m| m["group"] != "40k.fear.battle_brother");
                if rating != 0 {
                    mods.push(json!({"stat": "test.wp", "value": -10 * rating, "until": "encounter",
                                     "group": "40k.fear.battle_brother", "expiry": 0}));
                }
            }
            if rating != faced {
                self.s["units"][j]["fear_faced"] = json!(rating);
                self.event(json!({"actor": j, "battle_brother_fear": rating}));
            }
            return Ok(());
        }
        if rating <= faced {
            return Ok(());
        }
        self.s["units"][j]["fear_faced"] = json!(rating);
        let source = sources.iter().copied().filter(|&k| fear(self, k) == rating).min().unwrap_or(j);
        let modifier = fear_modifier(rating);
        let mut event = json!({"actor": source, "tester": j, "test": "wp", "kind": "fear", "modifier": modifier,
                               "fear": rating});
        if self.sheets[j]["card"]["effect_immunities"].as_array().is_some_and(|xs| xs.contains(&json!("fear"))) {
            event["result"] = json!("immune");
            self.event(event);
            return Ok(());
        }
        if !self.testable(j, "wp") {
            event["result"] = json!("missing wp");
            self.event(event);
            return Ok(());
        }
        self.pair = Some((j, source));
        let (success, degrees, _) = self.d100_roll(j, "wp", Some("fear"), modifier, "tens", &mut event, "", 101)?;
        self.event(event);
        if success {
            return Ok(());
        }
        let roll = self.die(100)? + 10 * degrees;
        // The last row runs to 9999: every roll finds a row.
        let row = shock_table().as_array().into_iter().flatten()
            .find(|r| r["min"].as_i64().unwrap_or(0) <= roll && roll <= r["max"].as_i64().unwrap_or(0))
            .cloned()
            .unwrap_or(Value::Null);
        self.s["units"][j]["shock_turn"] = self.s["units"][j]["turns"].clone();
        self.s["units"][j]["shock_source"] = json!(source);
        self.event(json!({"actor": j, "shock": roll, "result": row["summary"]}));
        self.shock_row(j, source, &row)?;
        self.bestial_test(j, "frightened")
    }

    /// abilities.Turn.shock_rounds: a Shock Table duration, rounds or dice
    /// with a bonus ("1d5+1").
    fn shock_rounds(&mut self, n: &Value) -> R<i64> {
        let text = n.as_str().map_or_else(|| n.to_string(), str::to_string);
        let (dice, plus) = text.split_once('+').unwrap_or((&text, ""));
        let plus = if plus.is_empty() { 0 } else { plus.trim().parse::<i64>().unwrap_or(0) };
        Ok(self.critical_roll(&json!(dice))? + plus)
    }

    /// abilities.Turn.shock_row: apply one Shock Table result (or its
    /// "after" part) to j.
    fn shock_row(&mut self, j: usize, source: usize, row: &Value) -> R<()> {
        let mut held = 0;
        if let Some(n) = row.get("half_actions") {
            if n == "snap" {
                if let Some(mods) = self.s["units"][j]["mods"].as_array_mut() {
                    mods.push(json!({"stat": "half_actions", "value": 1, "group": "40k.shock.snap",
                                     "until": "encounter", "expiry": 0}));
                }
                self.event(json!({"actor": j, "half_actions": "snap"}));
            } else {
                let rounds = self.critical_mod(j, "half_actions", 1, n)?;
                self.event(json!({"actor": j, "half_actions": rounds}));
            }
        }
        if let Some(penalty) = row.get("penalty") {
            // -10 (or -20) on all tests: the d100 tests, the d20 attack and
            // the d20 Parry and Dodge (the idiom table's steps).
            let value = penalty["value"].as_i64().unwrap_or(0);
            let group = if penalty["until"] == "snap" { "40k.shock.snap" } else { "40k.shock" };
            if let Some(mods) = self.s["units"][j]["mods"].as_array_mut() {
                for (stat, v) in [("test.all", value), ("accuracy", test_modifier_d20(value)),
                                  ("defense", value.div_euclid(10)), ("dodge", value.div_euclid(10))] {
                    mods.push(json!({"stat": stat, "value": v, "group": group, "until": "encounter", "expiry": 0}));
                }
            }
            self.sync_scores(j)?;
            self.event(json!({"actor": j, "test_penalty": value, "tests": "all", "rounds": penalty["until"]}));
        }
        if truthy(&row["no_approach"]) {
            let group = if row["no_approach"] == "snap" { "40k.shock.snap" } else { "40k.shock" };
            if let Some(mods) = self.s["units"][j]["mods"].as_array_mut() {
                mods.push(json!({"stat": "frightened_source", "value": source, "until": "encounter",
                                 "group": group, "expiry": 0}));
            }
        }
        for (key, stat) in [("no_actions", "ffg_stunned"), ("wild", "wild_attack")] {
            let Some(n) = row.get(key) else {
                continue;
            };
            let rounds = if n == "snap" {
                if let Some(mods) = self.s["units"][j]["mods"].as_array_mut() {
                    mods.push(json!({"stat": stat, "value": 1, "group": "40k.shock.snap",
                                     "until": "encounter", "expiry": 0}));
                }
                json!("snap")
            } else {
                let rolled = self.shock_rounds(n)?;
                let rounds = self.critical_mod(j, stat, 1, &json!(rolled))?;
                if key == "no_actions" {
                    held = rounds.as_i64().unwrap_or(0);
                }
                rounds
            };
            self.event(json!({"actor": j, "shocked": key, "rounds": rounds}));
        }
        if truthy(&row["prone"]) {
            self.s["units"][j]["prone"] = json!(true);
            self.event(json!({"actor": j, "knocked_prone": true}));
        }
        if truthy(&row["drop_weapon"]) {
            // Picking it up again takes the first turn after it can act.
            self.critical_mod(j, "weapon_dropped", 1, &json!(held + 1))?;
            self.event(json!({"actor": j, "drops_weapon": true}));
        }
        if let Some(after) = row.get("after") {
            self.s["units"][j]["shock_after"] = after.clone();
        }
        if let Some(spec) = row.get("test") {
            let stat = spec["stat"].as_str().unwrap_or("t").to_string();
            let modifier = spec["modifier"].as_i64().unwrap_or(0);
            let mut event = json!({"actor": j, "tester": j, "test": stat, "kind": "shock", "modifier": modifier});
            let passed = !self.testable(j, &stat)
                || self.d100_roll(j, &stat, Some("shock"), modifier, "tens", &mut event, "", 101)?.0;
            self.event(event);
            self.shock_row(j, source, &spec[if passed { "pass" } else { "fail" }])?;
        }
        if truthy(&row["catatonic"]) && self.s["units"][j]["conceded"] != json!(true) {
            self.s["units"][j]["conceded"] = json!(true);
            self.event(json!({"actor": j, "unconscious": "catatonic"}));
        }
        if truthy(&row["dies"]) {
            self.set_nat(j, "hp", json!(0));
            self.event(json!({"actor": j, "fear_death": true}));
        }
        Ok(())
    }

    /// abilities.Turn.critical_upkeep: start of j's turn, Blood Loss and the
    /// Critical Effects that risk death or more Damage.
    fn critical_upkeep(&mut self, j: usize) -> R<()> {
        if !self.present(j) || self.done() || self.ni(j, "hp") <= 0 {
            return Ok(());
        }
        for (stat, reason) in [("blood_loss", "blood loss"), ("death_chance", "critical injury")] {
            let chance = if stat == "blood_loss" {
                if self.mod_sum(j, stat) > 0 { 10 } else { 0 }
            } else {
                self.mod_sum(j, stat)
            };
            if chance > 0 {
                let face = self.die(100)?;
                let mut event = json!({"actor": j, "death_check": reason, "chance": chance, "roll": face});
                if face <= chance {
                    event["dies"] = json!(true);
                }
                self.event(event);
                if face <= chance {
                    self.set_nat(j, "hp", json!(0));
                    return Ok(());
                }
            }
        }
        let spill = self.s["units"][j].get("wound_chance").cloned().filter(|v| truthy(v));
        if let Some(spill) = spill {
            let face = self.die(100)?;
            let percent = spill["percent"].as_i64().unwrap_or(0);
            let mut event = json!({"actor": j, "wound_check": spill["percent"], "roll": face});
            if face > percent {
                self.event(event);
            } else {
                let text = spill["damage"].as_str().unwrap_or("1d10");
                let (dice, faces) = text.split_once('d').unwrap_or(("1", "10"));
                let (dice, faces) = (dice.parse::<i64>().unwrap_or(1), faces.parse::<i64>().unwrap_or(10));
                let mut sum = 0;
                for _ in 0..dice {
                    sum += self.die(faces)?;
                }
                let dealt = CRITICAL_DAMAGE_SCALE * sum;
                event["damage"] = json!(dealt);
                self.event(event);
                let hp = self.op("damage", json!({"hp": self.ni(j, "hp"), "amount": dealt}))?;
                self.set_nat(j, "hp", hp);
                self.forty_k_critical(j, j, "rending", Some("body"), false)?;
                self.survive(j)?;
            }
        }
        Ok(())
    }

    fn snare(&mut self, i: usize, j: usize, rating: i64) -> R<()> {
        let mut event = json!({"actor": i, "tester": j, "test": "ag", "kind": "snare_initial", "snare": rating});
        if !self.testable(j, "ag") {
            event["result"] = json!("missing Agility");
        } else if !self.d100_roll(j, "ag", Some("snare_initial"), -10 * rating, "tens", &mut event, "", 101)?.0 {
            self.s["units"][j]["snare"] = json!(rating.max(self.s["units"][j]["snare"].as_i64().unwrap_or(0)));
        }
        self.event(event);
        Ok(())
    }

    fn snare_escape(&mut self, i: usize, stat: &str, rating: i64) -> R<()> {
        let mut event = json!({"actor": i, "tester": i, "test": stat, "kind": "snare_escape", "snare": rating, "time": "main"});
        let (escaped, _, _) = self.d100_roll(i, stat, Some("snare_escape"), -10 * rating, "tens", &mut event, "", 101)?;
        self.event(event);
        if escaped {
            self.s["units"][i].as_object_mut().expect("validated unit").remove("snare");
        }
        Ok(())
    }

    /// abilities.Turn.d100_test: a d100 test by j; outcomes act from i.
    fn d100_test(&mut self, i: usize, j: usize, e: &Value) -> R<()> {
        let style = e.get("dos").and_then(Value::as_str).unwrap_or("tens").to_string();
        let Some(stat) = e.get("stat").and_then(Value::as_str).map(str::to_string) else {
            return unsupported("test record");
        };
        let kind = e.get("kind").and_then(Value::as_str).map(str::to_string);
        if kind.as_deref() == Some("unsettling") && !self.sees_with_senses(j, i, false) {
            return Ok(());
        }
        let modifier = e.get("modifier").and_then(Value::as_i64).unwrap_or(0);
        let mut event = json!({"actor": i, "tester": j, "test": stat});
        if let Some(kind) = &kind {
            event["kind"] = json!(kind);
        }
        let fail_on = e.get("fail_on").and_then(Value::as_i64).unwrap_or(101);
        let (mut success, degrees, face) =
            self.d100_roll(j, &stat, kind.as_deref(), modifier, &style, &mut event, "", fail_on)?;
        if let Some(o) = e.get("opposed") {
            let Some(k) = self.other(i) else {
                return unsupported("opposed test without an opponent");
            };
            event["opponent"] = json!(k);
            let ostat = o["stat"].as_str().unwrap_or("").to_string();
            let okind = o.get("kind").and_then(Value::as_str).map(str::to_string);
            let omod = o.get("modifier").and_then(Value::as_i64).unwrap_or(0);
            let (won, against, other_face) =
                self.d100_roll(k, &ostat, okind.as_deref(), omod, &style, &mut event, "opposed_", 101)?;
            if success && won {
                let mine = (degrees, self.characteristic(j, &stat)?.div_euclid(10), -face.unwrap_or(0));
                let theirs = (against, self.characteristic(k, &ostat)?.div_euclid(10), -other_face.unwrap_or(0));
                success = mine > theirs;
            } else {
                success = success && !won;
            }
            event["winner"] = if success { json!(j) } else if won { json!(k) } else { Value::Null };
        }
        self.event(event);
        let key = if success { "effects" } else { "fail" };
        for sub in e.get(key).and_then(Value::as_array).cloned().unwrap_or_default() {
            self.effect(i, &sub)?;
        }
        if e.get("retest") == Some(&json!(true)) && !success {
            // abilities RETEST: the tester rolls again each turn.
            let groups: Vec<Value> =
                e["fail"].as_array().into_iter().flatten().map(|m| m["group"].clone()).collect();
            let mut record = json!({"dos": style, "groups": groups, "modifier": modifier, "source": i, "stat": stat});
            if let Some(kind) = &kind {
                record["kind"] = json!(kind);
            }
            let mut kept: Vec<Value> = self.s["units"][j]
                .get("retests")
                .and_then(Value::as_array)
                .cloned()
                .unwrap_or_default()
                .into_iter()
                .filter(|r| r["groups"] != record["groups"])
                .collect();
            kept.push(record);
            self.s["units"][j]["retests"] = Value::Array(kept);
        }
        for sub in tier(e.get(if success { "degrees" } else { "fail_degrees" }), degrees) {
            self.effect(i, &sub)?;
        }
        Ok(())
    }

    /// abilities.Turn.power_roll: the Dark Heresy Power Roll.
    fn power_roll(&mut self, i: usize, e: &Value) -> R<()> {
        let Some((n, faces, _)) = e.get("dice").and_then(Value::as_str).and_then(parse_dice) else {
            return unsupported("power_roll record");
        };
        let mut rolls = Vec::new();
        for _ in 0..n {
            rolls.push(self.die(faces)?);
        }
        let total = rolls.iter().sum::<i64>() + e.get("bonus").and_then(Value::as_i64).unwrap_or(0);
        let threshold = e["threshold"].as_i64().unwrap_or(0);
        let success = total >= threshold;
        let mut event = json!({"actor": i, "power_roll": rolls, "total": total, "threshold": threshold,
                               "result": if success { "manifested" } else { "failed" }});
        let mut steps = 0;
        if success {
            if let Some(step) = e.get("step").and_then(Value::as_i64) {
                steps = (total - threshold).div_euclid(step);
                event["overbleed"] = json!(steps);
            }
        }
        self.event(event);
        for sub in e.get(if success { "effects" } else { "fail" }).and_then(Value::as_array).cloned().unwrap_or_default() {
            self.effect(i, &sub)?;
        }
        if success {
            for sub in tier(e.get("degrees"), steps) {
                self.effect(i, &sub)?;
            }
        }
        Ok(())
    }

    /// abilities.Turn.quick_contest: a GURPS resisted spell (Basic Set 3e
    /// revised p. 150-151): the caster's roll, capped over 16 at 16 or the
    /// resistance (for every subject: the turn has no living flag), then the subject's resistance roll unless the caster failed
    /// or rolled a critical success; the subject resists when it makes the
    /// roll by at least the caster's margin (ties to the subject, p. 87).
    fn quick_contest(&mut self, i: usize, j: usize, e: &Value) -> R<()> {
        let number = |k: &str| match e.get(k) {
            None => Some(0),
            Some(v) if is_int(v) => v.as_i64(),
            Some(_) => None,
        };
        let skill = e.get("skill").filter(|v| is_int(v)).and_then(Value::as_i64);
        let key = e.get("resist").and_then(Value::as_str).filter(|r| RESIST.contains(r)).map(str::to_string);
        let subs = e.get("effects").and_then(Value::as_array).cloned();
        let (Some(skill), Some(modifier), Some(offset), Some(key), Some(subs)) =
            (skill, number("modifier"), number("resist_modifier"), key, subs)
        else {
            return unsupported("quick_contest record");
        };
        let attrs = &self.sheets[j]["card"]["native_attributes"];
        let score = match attrs.get(key.as_str()) {
            None if key == "will" => attrs.get("iq"),
            found => found,
        };
        let Some(score) = score.filter(|v| is_int(v)).and_then(Value::as_i64) else {
            return reject(format!("quick contest needs the subject's {}", key.to_uppercase()));
        };
        let skill_total = skill + modifier;
        let resistance = score + offset;
        let target = skill_total.min(resistance.max(16));
        let rolls = [self.die(6)?, self.die(6)?, self.die(6)?];
        let total: i64 = rolls.iter().sum();
        let (success, critical) = gurps_success(total, target);
        let mut event = json!({"actor": i, "target": j, "quick_contest": key, "skill": target, "rolls": rolls,
                               "margin": target - total});
        if target != skill_total {
            event["capped_from"] = json!(skill_total);
        }
        let result = if !success {
            "failed"
        } else if critical && e.get("resisted_ability") != Some(&json!(true)) {
            "critical"
        } else {
            let against = [self.die(6)?, self.die(6)?, self.die(6)?];
            let opposed: i64 = against.iter().sum();
            let resisted = gurps_success(opposed, resistance).0 && resistance - opposed >= target - total;
            event["resistance"] = json!(resistance);
            event["resist_rolls"] = json!(against);
            event["resist_margin"] = json!(resistance - opposed);
            if resisted { "resisted" } else { "overcome" }
        };
        event["result"] = json!(result);
        self.event(event);
        if matches!(result, "critical" | "overcome") {
            for sub in &subs {
                self.effect(i, sub)?;
            }
        }
        Ok(())
    }

    /// abilities.Turn.creature_type_gate: None to go on, Some(None) when
    /// creature j is unaffected, Some(Some(effect)) for a by_type branch.
    fn creature_type_gate(&mut self, j: usize, e: &Value, profile: bool) -> R<Option<Option<Value>>> {
        let card = self.sheets[j]["card"].clone();
        let mut matches: Vec<&Value> = ["only", "except"].iter().filter_map(|k| e.get(*k)).collect();
        if let Some(branches) = e.get("by_type").and_then(Value::as_array) {
            matches.extend(branches.iter());
        }
        let parts: Vec<(bool, bool)> = matches.iter().map(|m| match_parts(m)).collect();
        if parts.iter().any(|p| p.0) {
            let Some(record) = card.get("type") else {
                return reject("creature type filter needs the target's creature type");
            };
            if !creature_type(record) {
                return unsupported("card creature type");
            }
        }
        // A card without an alignment is neutral on both axes (abilities.ALIGNMENTS).
        if parts.iter().any(|p| p.1) && !card.get("alignment").map_or(true, alignment_name) {
            return unsupported("card alignment");
        }
        for key in ["only", "except"] {
            if let Some(m) = e.get(key) {
                if !type_match_shape(m) {
                    return unsupported(format!("creature type match {key}"));
                }
                if target_matches(&card, m) != (key == "only") {
                    self.event(json!({"actor": j, "unaffected": key}));
                    return Ok(Some(None));
                }
            }
        }
        let Some(branches) = e.get("by_type") else {
            return Ok(None);
        };
        let Some(branches) = branches.as_array().filter(|b| !b.is_empty()) else {
            return unsupported("by_type branches");
        };
        for (n, branch) in branches.iter().enumerate() {
            let Some(alt) = branch.get("effect").filter(|a| a.is_object()) else {
                return unsupported("by_type branch");
            };
            let mut shape = branch.clone();
            shape.as_object_mut().expect("branch record").remove("effect");
            if !type_match_shape(&shape)
                || alt.get("op").and_then(Value::as_str).map_or(true, |o| {
                    (o == "profile") != profile || matches!(o, "guard" | "summon" | "dismiss" | "disarm" | "dream_call")
                })
                || ["radius", "cone", "line", "reflect_tag", "only", "except", "by_type"].iter().any(|k| alt.get(*k).is_some())
            {
                return unsupported("by_type branch");
            }
            if target_matches(&card, &shape) {
                self.event(json!({"actor": j, "by_type": n}));
                return Ok(Some(Some(alt.clone())));
            }
        }
        Ok(None)
    }

    /// abilities.Turn.effect: the target, reflection, immunity, spell
    /// resistance, the save and its outcome, then the op.
    fn base_effect(&mut self, i: usize, e: &Value, op: &str) -> R<()> {
        let op = op.to_string();
        let j = if e.get("target") == Some(&json!("other")) {
            match self.other(i) {
                Some(j) => j,
                None => return unsupported(format!("{op} effect without a target")),
            }
        } else {
            i
        };
        if op == "reflect" {
            self.window.insert("reflected".into(), json!(true));
            return Ok(());
        }
        let tag = e.get("reflect_tag").filter(|t| truthy(t)).cloned();
        if let Some(tag) = tag.filter(|_| i != j) {
            let mut fresh = Map::new();
            fresh.insert("reflect_tag".into(), tag.clone());
            let old = std::mem::replace(&mut self.window, fresh);
            let fired = self.fire(j, "targeted", None);
            let reflected = self.window.get("reflected") == Some(&json!(true));
            self.window = old;
            fired?;
            if reflected {
                self.event(json!({"actor": j, "reflected": tag, "target": i}));
                let mut back = e.clone();
                back["target"] = json!("self");
                back["reflect_tag"] = Value::Null;
                return self.base_effect(i, &back, &op);
            }
        }
        let condition = e.get("condition").filter(|v| truthy(v));
        let tag = condition.or(e.get("kind")).cloned().unwrap_or(Value::Null);
        let immune = self.sheets[j]["card"].get("effect_immunities").and_then(Value::as_array)
            .is_some_and(|l| l.contains(&tag));
        if immune || (tag == "photon_flash" && self.best_mod(j, "photon_flash_immune") > 0) {
            self.event(json!({"actor": j, "immune": tag}));
            return Ok(());
        }
        if op != "profile" && TYPE_FILTERS.iter().any(|k| e.get(*k).is_some()) {
            // abilities.Turn.effect: the target's creature type, before spell
            // resistance and the save; an unaffected target draws no dice.
            // A profile is gated in profile.
            if matches!(op.as_str(), "guard" | "summon" | "dismiss" | "disarm") {
                return unsupported(format!("creature type filter on {op}"));
            }
            match self.creature_type_gate(j, e, false)? {
                None => {}
                Some(None) => return Ok(()),
                Some(Some(mut alt)) => {
                    alt["target"] = e.get("target").cloned().unwrap_or(json!("self"));
                    return self.effect(i, &alt);
                }
            }
        }
        if op == "ability_damage" {
            // ABILITY_IMMUNE, before spell resistance and the save, and
            // after the creature type gate (abilities.Turn.effect).
            let ability = e.get("ability").and_then(Value::as_str).unwrap_or("");
            let drain = e.get("drain").is_some_and(truthy);
            let why = loss_immunity(&self.sheets[j]["card"], ability, drain).or_else(|| {
                // "living": only a living target (abilities.Turn.effect).
                (e.get("living").is_some_and(truthy) && !living(&self.sheets[j]["card"])).then_some("not living")
            });
            if let Some(why) = why {
                let mut event = json!({"actor": i, "target": j, "effect": "ability_damage", "stat": ability,
                                       "immune": why});
                if drain {
                    event["drain"] = json!(true);
                }
                self.event(event);
                return Ok(());
            }
        }
        match op.as_str() {
            // One entanglement at a time: a creature already entangled is not
            // entangled again and rolls nothing (abilities.Turn.effect).
            "entangle" if self.s["units"][j].get("entangled").is_some() => return Ok(()),
            "inspect_resistance" => {
                // A private record of the target's resistances, kept on the
                // inspecting unit by target index; no roll, no dice.
                let card = &self.sheets[j]["card"];
                let known = json!({
                    "resistance": card.get("resistance").cloned().unwrap_or_else(|| json!({})),
                    "immunities": card.get("effect_immunities").cloned().unwrap_or_else(|| json!([])),
                    "sr": self.sr(j),
                    "critical": self.nb(j, "critical_immune") || truthy(&self.form(j)["critical_immune"]),
                    "sovereignty": self.mod_sum(j, "sovereignty") != 0,
                });
                let unit = self.s["units"][i].as_object_mut().expect("validated unit");
                let assessed = unit.entry("assessed").or_insert_with(|| json!({}));
                assessed[j.to_string()] = known.clone();
                self.event(json!({"actor": i, "assessed": j, "private_to": i, "knowledge": known}));
                return Ok(());
            }
            "release" => {
                // Not held by a creature: an escape from an entanglement.
                if self.s["units"][j].get("held_by").is_none() {
                    return self.escape(j);
                }
                // An escape: Strength against the holder's DC.
                let Some(owner) = self.s["units"][j].get("held_by").and_then(Value::as_u64).map(|o| o as usize)
                    .filter(|&o| o < self.ids.len()) else {
                    return unsupported("release without a hold");
                };
                let Some(dc) = self.s["units"][owner].get("holding").and_then(|h| h.get("escape")).and_then(Value::as_i64) else {
                    return unsupported("release without a hold");
                };
                // A Strength check: check.str and check.* apply.
                let check_mod = self.check_mod(j, "str");
                let total = self.die(20)? + self.ability_mod(j, "str") + self.ability(j, "str")? + check_mod;
                // The holder's DC moves with its Strength like D35E's CMD
                // (module/actor/entity.js:3043, modDiffs.str).
                let dc = dc + self.ability(owner, "str")?;
                let mut event = json!({"escape": total, "dc": dc});
                if check_mod != 0 {
                    event["check_mod"] = json!(check_mod);
                }
                self.event(event);
                if total >= dc {
                    self.release(owner);
                }
                return Ok(());
            }
            "quick_contest" => return self.quick_contest(i, j, e),
            "test" => return self.d100_test(i, j, e),
            "power_roll" => return self.power_roll(i, e),
            "hold" | "trip" => {
                let turns = self.s["units"][i]["turns"].as_i64().unwrap_or(0);
                if op == "hold"
                    && (self.s["units"][i].get("hold_until").and_then(Value::as_i64).unwrap_or(0) > turns
                        || self.s["units"][i].get("holding").is_some()
                        || self.s["units"][j].get("held_by").is_some())
                {
                    return Ok(());
                }
                let strength = self.ability_mod(j, "str") + self.ability(j, "str")?;
                let mut plain = 0;
                let defense = if op == "trip" {
                    let immune = self.sheets[j]["card"].get("effect_immunities").and_then(Value::as_array)
                        .is_some_and(|l| l.contains(&json!("trip")));
                    if immune {
                        return Ok(());
                    }
                    // SRD Trip: the defender's better opposed Strength or
                    // Dexterity check, each with its own check modifiers.
                    let dexterity = self.ability_mod(j, "dex") + self.ability(j, "dex")?;
                    plain = strength.max(dexterity);
                    (strength + self.check_mod(j, "str")).max(dexterity + self.check_mod(j, "dex"))
                } else {
                    let defense = self.grapple_defense(j)?;
                    let recharge = e["recharge"].as_str().ok_or_else(|| Stop::Unsupported("hold recharge".into()))?.to_string();
                    let until = turns + self.roll(&recharge)? + 1;
                    self.s["units"][i]["hold_until"] = json!(until);
                    defense
                };
                let bonus = e["bonus"].as_i64().ok_or_else(|| Stop::Unsupported(format!("{op} bonus")))?;
                // The fused bonus moves with the attacker's Strength like D35E's
                // CMB (module/actor/entity.js:3041-3042, modDiffs.str). The trip
                // attempt is the attacker's Strength check; a grapple check is
                // not an ability check.
                let check_mod = if op == "trip" { self.check_mod(i, "str") } else { 0 };
                let x = self.die(20)? + bonus + self.ability(i, "str")? + check_mod;
                let y = self.die(20)? + defense;
                let mut event = json!({"actor": i, "contest": op, "total": x, "opposed": y});
                if check_mod != 0 {
                    event["check_mod"] = json!(check_mod);
                }
                if op == "trip" && defense != plain {
                    event["opposed_check_mod"] = json!(defense - plain);
                }
                self.event(event);
                if x > y {
                    if op == "trip" {
                        self.s["units"][j]["prone"] = json!(true);
                        let follow = e.get("follow").cloned().ok_or_else(|| Stop::Unsupported("trip follow-up".into()))?;
                        if let Some(blocker) = self.power_blocker(i, std::slice::from_ref(&follow)) {
                            self.event(json!({"actor": i, "target": j, "trip_follow_up_skipped": blocker}));
                        } else {
                            self.effect(i, &follow)?;
                        }
                        return Ok(());
                    }
                    if !e["escape"].is_i64() || !e["pulse"].is_object() {
                        return unsupported("grapple hold");
                    }
                    self.s["units"][i]["holding"] = json!({"target": j, "escape": e["escape"], "pulse": e["pulse"]});
                    self.s["units"][j]["held_by"] = json!(i);
                }
                return Ok(());
            }
            "dream_call" => {
                if e.get("target") != Some(&json!("other")) || j == i {
                    return unsupported("dream without an opponent");
                }
                let used = self.dream(i)["used"].as_i64().unwrap_or(0);
                let id = self.ids[j].clone();
                self.s["units"][i]["dreams"][id.as_str()] =
                    json!({"active": true, "engaged": false, "used": used, "round": -1});
                self.partner[i] = Some(j);
                self.sync_dream(i);
                return Ok(());
            }
            _ => {}
        }
        if truthy(e.get("sr").unwrap_or(&Value::Null)) {
            let mut x = self.die(20)?;
            if self.mod_sum(i, "sovereignty") != 0 {
                x = x.max(self.die(20)?);
            }
            let sr = self.sr(j);
            let Some(target) = sr.as_i64() else {
                return unsupported("spell resistance");
            };
            let Some(cl) = e.get("cl").and_then(Value::as_i64) else {
                return unsupported("spell resistance without a caster level");
            };
            let penetration = self.spell_mod(i, e, "spell_penetration");
            let mut event = json!({"sr": sr, "roll": x, "cl": e["cl"]});
            if penetration != 0 {
                event["penetration"] = json!(penetration);
            }
            self.event(event);
            let pierced = self.op("d20_check", json!({"raw": x, "total": x + cl + penetration, "target": target, "natural": false}))?;
            if pierced != json!(true) {
                return Ok(());
            }
        }
        let saved = match e.get("save") {
            None => false,
            Some(kind) => {
                let (Some(kind), Some(dc)) = (kind.as_str(), e.get("dc").and_then(Value::as_i64)) else {
                    return unsupported("effect save record");
                };
                let contexts = e.get("contexts").and_then(Value::as_array).cloned().unwrap_or_default();
                let dc = dc + self.spell_mod(i, e, "spell_dc");
                self.save(j, kind, dc, &contexts)?
            }
        };
        if op == "dot" {
            return self.afflict(i, j, e, saved);
        }
        if op == "entangle" {
            return self.entangle(i, j, e, saved);
        }
        if op == "adapt" {
            // abilities.Turn.effect: the actor reads the foe when the foe's
            // save succeeds; repeated reads stack.
            if saved {
                let Some(group) = e.get("group").and_then(Value::as_str).filter(|g| !g.is_empty()) else {
                    return unsupported("modifier group");
                };
                // Outlining (faerie fire) and invisibility are both ported.
                let mods = self.s["units"][i]["mods"].as_array_mut().expect("validated unit");
                mods.push(json!({"stat": "defense", "value": 0, "group": group, "until": "encounter", "expiry": 0}));
            }
            self.event(json!({"actor": i, "adapted": saved}));
            return Ok(());
        }
        let half = truthy(e.get("half").unwrap_or(&Value::Null));
        let window = op == "energy" && half && e.get("save") == Some(&json!("ref")) && !self.evasion_blocked(j);
        let outcome = self.op(
            "save_outcome",
            json!({"saved": saved, "half": half, "evasion_window": window,
                   "evasion": window && self.mod_sum(j, "evasion") > 0,
                   "improved": window && self.mod_sum(j, "improved_evasion") > 0}),
        )?;
        match outcome.as_str() {
            Some("negated") => return Ok(()),
            Some("evaded") => {
                self.event(json!({"actor": j, "effect": "evasion", "value": 0}));
                return Ok(());
            }
            _ => {}
        }
        let halved = outcome == json!("half");
        if op == "energy" {
            if let Some(n) = e.get("packets") {
                let Some(n) = n.as_u64() else {
                    return unsupported("energy packets");
                };
                // Immunity and resistance to the spell are checked once above.
                let mut packet = e.clone();
                for k in ["packets", "sr", "cl"] {
                    packet.as_object_mut().expect("effect record").remove(k);
                }
                for _ in 0..n {
                    self.effect(i, &packet)?;
                }
                return Ok(());
            }
        }
        if !matches!(
            op.as_str(),
            "energy" | "profile" | "mod" | "remove" | "guard" | "replace_ac" | "dodge_ac" | "cancel" | "pass" | "reroll"
                | "recover" | "purge" | "heal" | "restore" | "concede" | "substitute" | "save_bonus" | "check"
                | "native_check" | "opposed" | "relocate" | "ability_damage" | "ability_heal"
        ) {
            return unsupported(format!("{op} effect"));
        }
        if let Some(fate) = e.get("fate_recovery") {
            if fate != &json!(true) || op != "heal" || e["value"] != json!("1d5")
                || e.as_object().is_none_or(|spec| spec.len() != 3)
            {
                return unsupported("invalid Fate recovery");
            }
        }
        let raw = match e.get("value") {
            None => 0,
            Some(v) if is_int(v) => v.as_i64().unwrap_or(0),
            Some(Value::String(x)) => self.effect_roll(x, e)?,
            Some(_) => return unsupported(format!("value on {op} effect")),
        };
        let mut value = self.op("halve", json!({"value": raw, "halve": halved}))?.as_i64().unwrap_or(0);
        if matches!(op.as_str(), "heal" | "restore" | "energy") && value < 0 {
            return reject("negative restoration");
        }
        match op.as_str() {
            "energy" => {
                let Some(kind) = e.get("kind").and_then(Value::as_str) else {
                    return unsupported("energy without a kind");
                };
                if e.get("ffg_hit").is_some() || kind == "physical" {
                    let dr = if e.get("ffg_hit").is_some() { self.focus_hit_soak(i, j, value, e)? } else { self.dr(j)? };
                    let armor = self.op(
                        "armor_damage",
                        json!({"raw": value, "dr": dr, "ignores_armor": false, "multiplier": 1}),
                    )?;
                    value = armor["final"].as_i64().unwrap_or(0);
                }
                let mut resistance = if truthy(e.get("bypass").unwrap_or(&Value::Null)) {
                    json!(0)
                } else {
                    self.resistance(j, kind)
                };
                if resistance == json!("immune") && truthy(e.get("ignore_immunity").unwrap_or(&Value::Null)) {
                    resistance = json!(0);
                }
                if self.mod_sum(j, "sovereignty") != 0 && !matches!(kind, "radiant" | "force" | "divine") {
                    resistance = json!("immune");
                }
                value = self.typed(j, kind, value, &resistance)?;
                let taken = self.absorb(j, value);
                let hp = self.op("damage", json!({"hp": self.ni(j, "hp"), "amount": taken}))?;
                self.set_nat(j, "hp", hp);
                if value > 0 && (e.get("ffg_hit").is_some() || kind == "fire") {
                    // abilities 40K CRITICAL DAMAGE: fire is Energy Damage
                    // to the body (DEATHWATCH core p. 260).
                    let location = self.hit_location.take().unwrap_or_else(|| "body".to_string());
                    let kind = if kind == "fire" { "energy" } else { kind }.to_string();
                    self.forty_k_critical(i, j, &kind, Some(&location), nightmare_bane(e))?;
                }
                self.survive(j)?;
                if value != 0 && j != i {
                    let score = self.s["score"][i].as_i64().unwrap_or(0);
                    self.s["score"][i] = json!(score + 1);
                }
                let crit_immune = self.nb(j, "critical_immune") || truthy(&self.form(j)["critical_immune"]);
                // A 40K card's Critical Damage (forty_k_critical) replaces the
                // location table.
                let forty_k = self.sheets[j]["card"].get("critical_damage").is_some();
                if self.ni(j, "hp") <= 0 && !crit_immune && !forty_k {
                    let head_hit = e["ffg_hit"]["location"] == json!("head") && !self.nb(j, "no_head");
                    let table = self.critical_table(j, value, head_hit.then_some("Head"))?;
                    self.event(json!({"location": table["location"], "severity": table["severity_d6"],
                                      "consequence": table["consequence"]}));
                }
                // abilities DAMAGED (Turn.done records the winner, so it
                // is asked only when there are effects to follow).
                if let Some(subs) = e.get("damaged").and_then(Value::as_array).cloned() {
                    if value > 0 && !self.done() {
                        for sub in subs {
                            self.effect(i, &sub)?;
                        }
                    }
                }
            }
            "heal" => {
                let pool = e.get("from_pool").and_then(Value::as_str).map(String::from);
                if e["fate_recovery"] == json!(true) {
                    let constitution = effective_score(
                        &self.sheets[j]["card"], &self.s["units"][j]["mods"], "con",
                    )?;
                    let toughness_bonus = (score_modifier(constitution) + 3).clamp(0, 7);
                    let remaining = self.spend_fate(j)?;
                    let fatigue = self.s["units"][j]["fatigue"].as_i64().unwrap_or(0);
                    let restored = fatigue.min(1);
                    self.s["units"][j]["fatigue"] = json!(fatigue - restored);
                    self.event(json!({
                        "actor": j, "fate_recovery": true, "wounds_roll": value,
                        "toughness_bonus": toughness_bonus, "fatigue_removed": restored, "fate_left": remaining,
                    }));
                    value = 4 * (value + toughness_bonus);
                }
                let left = pool.as_ref().map(|p| self.left(j, p));
                let out = self.op(
                    "heal",
                    json!({"hp": self.ni(j, "hp"), "max_hp": self.ni(j, "max_hp"), "value": value, "pool": left}),
                )?;
                self.set_nat(j, "hp", out[0].clone());
                if let Some(p) = pool {
                    self.set_left(j, &p, out[1].clone());
                }
            }
            "restore" => {
                let Some(pool) = e.get("pool").and_then(Value::as_str) else {
                    return unsupported("restore without a pool");
                };
                let max = self.sheets[j]["card"]["pools"][pool]["max"].clone();
                let out = self.op("restore", json!({"left": self.left(j, pool), "max": max, "value": value}))?;
                self.set_left(j, &pool, out);
            }
            "substitute" | "save_bonus" => {
                self.window.insert(op.clone(), json!(value));
            }
            "purge" => {
                let mods = self.s["units"][j]["mods"].as_array().cloned().unwrap_or_default();
                let group = e["groups"]
                    .as_array()
                    .and_then(|gs| gs.iter().find(|g| mods.iter().any(|m| &m["group"] == *g)).cloned());
                let Some(group) = group else {
                    return unsupported("purge without a matching condition");
                };
                let kept: Vec<Value> = mods.into_iter().filter(|m| m["group"] != group).collect();
                self.s["units"][j]["mods"] = Value::Array(kept);
                self.sync_scores(j)?;
                self.event(json!({"actor": i, "removed": group}));
            }
            "recover" => self.pending_recovery = true,
            "pass" | "reroll" | "cancel" => {
                self.window.insert(op.clone(), json!(true));
            }
            "guard" => {
                let ac = self.window.get("ac").and_then(Value::as_i64).unwrap_or(0);
                self.window.insert("ac".into(), json!(ac + value));
                self.window.insert("reply".into(), e.get("reply").cloned().unwrap_or(Value::Null));
            }
            "replace_ac" => {
                let ac = self.window.get("ac").and_then(Value::as_i64).unwrap_or(0);
                self.window.insert("ac".into(), json!(ac.max(value)));
            }
            "dodge_ac" => {
                let ac = self.window.get("ac").and_then(Value::as_i64).unwrap_or(0);
                self.window.insert("ac".into(), json!(ac + value));
            }
            "concede" => self.s["units"][j]["conceded"] = json!(true),
            "check" | "native_check" | "opposed" => {
                // skill_check.check_35e / check_gurps on the turn's dice; the
                // nested effects run, in order, only on a success.
                let int = |k: &str| e.get(k).filter(|v| is_int(v)).and_then(Value::as_i64);
                let mut modifier = match e.get("modifier") {
                    None => 0,
                    Some(_) => int("modifier").ok_or_else(|| Stop::Unsupported(format!("{op} record")))?,
                };
                let context = e.get("context").and_then(Value::as_str);
                let label = match context {
                    Some("night_visual_perception") => {
                        let stat = if op == "native_check" { "night_visual_vision" } else { "night_visual_spot" };
                        modifier += self.best_mod(j, stat);
                        "night visual perception"
                    }
                    Some("nonpenetrating_toxin_or_disease") => {
                        modifier += self.best_mod(j, "sealed_toxin_disease_ht");
                        "nonpenetrating toxin or disease"
                    }
                    Some("olfactory_fear") => {
                        modifier += self.best_mod(j, "olfactory_fright_will");
                        "olfactory Fright Check"
                    }
                    Some("fettered_focus") => "Fettered Focus",
                    _ => "ability",
                };
                let Some(subs) = e.get("effects").and_then(Value::as_array).cloned() else {
                    return unsupported(format!("{op} record"));
                };
                let result = if op == "native_check" {
                    let Some(skill) = int("skill") else {
                        return unsupported(format!("{op} record"));
                    };
                    if context == Some("olfactory_fear") {
                        modifier = modifier.min(13i64.saturating_sub(skill));
                    }
                    let rolls = [self.die(6)?, self.die(6)?, self.die(6)?];
                    let total: i64 = rolls.iter().sum();
                    let effective = skill + modifier;
                    let success = if context == Some("fettered_focus") {
                        gurps_success(total, effective).0
                    } else {
                        total <= effective
                    };
                    let margin = effective - total;
                    let critical_on_17_at = if context == Some("fettered_focus") { 15 } else { 14 };
                    let header = format!(
                        "═══ SKILL CHECK: {label} (GURPS) ═══\n3d6 roll: [{}, {}, {}] = {total}  vs target {effective} (skill {modifier:+} applied)\nRESULT: {}",
                        rolls[0], rolls[1], rolls[2], if success { "SUCCESS" } else { "FAILURE" }
                    );
                    json!({"mode": "check", "system": "GURPS", "label": label, "skill": skill, "modifier": modifier,
                           "effective_skill": effective, "roll_3d6": total, "rolls": rolls, "margin": margin,
                           "success": success,
                           "critical_success": total <= 4 || (total == 5 && effective >= 15) || (total == 6 && effective >= 16),
                           "critical_failure": total >= 18 || (total == 17 && effective <= critical_on_17_at) || (!success && margin <= -10),
                           "header": header})
                } else {
                    let dc = if op == "check" {
                        int("dc")
                    } else {
                        match int("opponent") {
                            Some(o) => Some(self.die(20)? + o + 1),
                            None => None,
                        }
                    };
                    let Some(dc) = dc else {
                        return unsupported(format!("{op} record"));
                    };
                    let roll = self.die(20)?;
                    let total = roll + modifier;
                    let success = total >= dc;
                    let header = format!(
                        "═══ SKILL CHECK: {label} (3.5e) ═══\nd20 roll: {roll} + modifier {modifier:+} = {total}  vs DC {dc}\nRESULT: {}",
                        if success { "SUCCESS" } else { "FAILURE" }
                    );
                    json!({"mode": "check", "system": "3.5e", "label": label, "dc": dc, "modifier": modifier,
                           "roll_d20": roll, "total": total, "success": success, "critical": roll == 20,
                           "fumble": roll == 1, "header": header})
                };
                let success = result["success"] == json!(true);
                self.event(result);
                if success {
                    for sub in &subs {
                        self.effect(i, sub)?;
                    }
                }
            }
            "relocate" => value = self.relocate(i, j, e)? as i64,
            "profile" => self.profile(i, e, false)?,
            "ability_damage" | "ability_heal" => {
                self.ability_loss(i, j, e, value)?;
                return Ok(());
            }
            _ => {
                // mod / remove
                let stat = e["stat"].as_str().unwrap_or("");
                let group = match e.get("group") {
                    Some(g) if g.is_string() => g.clone(),
                    Some(_) => return unsupported("modifier group"),
                    None => json!(stat),
                };
                // abilities.validate_effect: a bonus type is a string.
                if op == "mod" && e.get("bonus").is_some_and(|b| !b.is_string()) {
                    return unsupported("modifier bonus type");
                }
                // abilities.Turn.entangle's stand-in Dexterity skips the check.
                if op == "mod" && !e.get("_stand_in").is_some_and(truthy) {
                    check_ability_mod(&self.sheets[j]["card"], stat)?;
                }
                if !e.get("stack").is_some_and(truthy) {
                    let mods = self.s["units"][j]["mods"].as_array().cloned().unwrap_or_default();
                    // TEMP_HP: pools overlap, so a larger pool of the group stays.
                    let pool = (op == "mod" && stat == "temp_hp").then_some(value);
                    let larger = |m: &Value| pool.is_some_and(|v| m["stat"] == "temp_hp" && m["value"].as_i64().is_some_and(|x| x > v));
                    let kept: Vec<Value> = mods.into_iter().filter(|m| m["group"] != group || larger(m)).collect();
                    self.s["units"][j]["mods"] = Value::Array(kept);
                }
                if op == "mod" {
                    mod_stat(stat)?;
                    let until = e.get("until").and_then(Value::as_str).unwrap_or("start").to_string();
                    let expiry = self.op(
                        "mod_expiry",
                        json!({"turns": self.s["units"][j]["turns"], "duration": e.get("turns").cloned().unwrap_or(json!(1)),
                               "until": until, "own_turn": j == self.i}),
                    )?;
                    let mut record = json!({"stat": stat, "value": value, "group": group, "until": until, "expiry": expiry});
                    if let Some(b) = e.get("bonus") {
                        record["bonus"] = b.clone();
                    }
                    if let Some(b) = e.get("dr_bypass") {
                        record["dr_bypass"] = b.clone();
                    }
                    if let Some(mods) = self.s["units"][j]["mods"].as_array_mut() {
                        mods.push(record);
                    }
                }
                self.sync_scores(j)?;
            }
        }
        self.event(json!({"actor": i, "target": j, "effect": op, "value": value}));
        if op == "energy" {
            if let Some(knockback) = e["ffg_hit"].get("knockback") {
                self.telekinetic_knockback(i, j, knockback)?;
            }
            if self.alive(j) {
                if let Some(rating) = e["ffg_hit"]["snare"].as_i64() {
                    self.snare(i, j, rating)?;
                }
                if let Some(stun) = e["ffg_hit"].get("stun_test") {
                    self.ffg_stun(i, j, stun, value, nightmare_bane(e))?;
                }
            }
        }
        // abilities DEATHBLOW: a Stomp that slays it lets it strike back too.
        if op == "energy"
            && e.get("condition").and_then(Value::as_str) == Some("stomp")
            && self.ni(j, "hp") <= 0
            && self.sheets[j]["card"].get("deathblow").is_some()
            && self.s["units"][j].get("deathblow_used") != Some(&json!(true))
        {
            self.deathblow(j)?;
        }
        Ok(())
    }

    /// abilities.effect_value: "-NdS+K" rolls NdS+K and negates it; empower
    /// adds half the rolled dice (not the flat bonus), rounded down (PRC8
    /// PRCMaximizeOrEmpower); maximize with empower is the dice maximum plus
    /// half the rolled dice (SRD 3.5 Empower Spell).
    fn effect_roll(&mut self, expr: &str, e: &Value) -> R<i64> {
        let empower = e.get("empower").is_some_and(truthy);
        let maximize = e.get("maximize").is_some_and(truthy);
        let (sign, body) = match expr.strip_prefix('-') {
            Some(rest) => (-1, rest),
            None => (1, expr),
        };
        let Some((count, sides, modifier)) = parse_dice(body) else {
            return reject(format!("Bad dice expression: {} (expected e.g. '1d10+3')", py_repr(&json!(body))));
        };
        let mut dice = 0;
        for _ in 0..count {
            dice += self.die(sides)?;
        }
        if empower {
            let top = if maximize { count as i64 * sides as i64 } else { dice };
            dice = top + dice.div_euclid(2);
        }
        Ok(sign * (dice + modifier))
    }

    /// abilities.Turn.spell_mod: caster i's SPELL_STATS modifiers that apply
    /// to effect e (the plain stat and each of its spell tags).
    fn spell_mod(&self, i: usize, e: &Value, stat: &str) -> i64 {
        let Some(tags) = e.get("spell").and_then(Value::as_array) else {
            return 0;
        };
        self.mod_sum(i, stat)
            + tags.iter().filter_map(Value::as_str).map(|t| self.mod_sum(i, &format!("{stat}.{t}"))).sum::<i64>()
    }

    /// abilities.roll: an int as is, else a dice expression from the tape.
    fn roll(&mut self, expr: &str) -> R<i64> {
        let Some((count, sides, modifier)) = parse_dice(expr) else {
            return reject(format!("Bad dice expression: {} (expected e.g. '1d10+3')", py_repr(&json!(expr))));
        };
        let mut total = modifier;
        for _ in 0..count {
            total += self.die(sides)?;
        }
        Ok(total)
    }

    /// abilities.Turn.profile_offsets.
    fn profile_offsets(&self, i: usize, e: &Value) -> R<Vec<i64>> {
        let mut offsets: Vec<i64> = match e.get("offsets") {
            None => vec![0],
            Some(Value::String(x)) if x == "iterative" => {
                let bab = self.sheets[i]["card"]["bab"].as_i64().unwrap_or(0);
                let extra = e.get("extra_slots").and_then(Value::as_i64).unwrap_or(0);
                let mut bonuses = Vec::new();
                let mut b = bab;
                while b >= 1 {
                    bonuses.push(b);
                    b -= 5;
                }
                if bonuses.is_empty() {
                    bonuses.push(bab);
                }
                if self.mod_sum(i, "extra") > 0 {
                    bonuses.insert(0, bab);
                }
                let mut out = vec![0; extra.max(0) as usize];
                out.extend(bonuses.into_iter().map(|b| b - bab));
                out
            }
            Some(Value::Array(a)) if a.iter().all(is_int) => a.iter().filter_map(Value::as_i64).collect(),
            Some(_) => return unsupported("profile offsets"),
        };
        if e.get("_spent_slot") == Some(&json!(true)) && !offsets.is_empty() {
            offsets.remove(0);
        }
        Ok(offsets)
    }

    fn crippled(&self, k: usize, limb: &Value) -> bool {
        self.nat(k, "crippled").as_array().is_some_and(|c| c.contains(limb))
    }

    /// abilities.Turn.warblade_bonus.
    fn warblade_bonus(&self, i: usize, feature: &str) -> i64 {
        let c = &self.sheets[i]["card"];
        if !c.get("warblade_features").and_then(Value::as_array).is_some_and(|f| f.contains(&json!(feature))) {
            return 0;
        }
        let int = c["attributes"]["int"].as_i64().unwrap_or(10);
        let intelligence = 0.max((int - 10).div_euclid(2) + self.ability(i, "int").unwrap_or(0));
        if feature == "Battle Clarity" {
            if self.s["units"][i].get("flat_footed") == Some(&json!(true)) {
                return 0;
            }
            return intelligence.min(c["classes"]["warblade"].as_i64().unwrap_or(0));
        }
        intelligence
    }

    /// abilities.flanks: roster.Turn.flanking_pair names this attacker and target.
    fn flanks(&self, i: usize, j: usize) -> bool {
        self.flanking_pair == Some((i, j)) && self.mod_sum(j, "cannot_be_flanked") <= 0
    }

    /// abilities.dex_denied: this strike denies j its Dexterity bonus to AC,
    /// either by a loss the AC already applied or by flat-footedness unless a
    /// zero binding records retained Dexterity (Uncanny Dodge).
    fn dex_denied(&self, j: usize, loses_dodge: bool) -> bool {
        let flat_footed = self.s["units"][j].get("flat_footed") == Some(&json!(true));
        let dex_denial_zero = self.sheets[j]["card"].get("dex_denial_loss") == Some(&json!(0));
        loses_dodge || (flat_footed && !dex_denial_zero)
    }

    /// abilities.Turn.cunning: flat-footed or the adjudicated flank, melee only.
    fn cunning(&self, i: usize, j: usize, e: &Value) -> i64 {
        if e.get("ranged").is_some_and(truthy) || e.get("check_bonus").is_some() {
            return 0;
        }
        if self.s["units"][j].get("flat_footed").is_some_and(truthy) || self.flanks(i, j) {
            return self.warblade_bonus(i, "Battle Cunning");
        }
        0
    }

    /// abilities.Turn.grapple_defense: the card's grapple bonus, else its
    /// base attack bonus and Strength modifier, moving with its Strength.
    fn grapple_defense(&self, j: usize) -> R<i64> {
        let card = &self.sheets[j]["card"];
        Ok(match card.get("grapple") {
            Some(g) => g.as_i64().ok_or_else(|| Stop::Unsupported("grapple bonus".into()))? + self.ability(j, "str")?,
            None => card["bab"].as_i64().unwrap_or(0) + self.ability_mod(j, "str") + self.ability(j, "str")?,
        } + self.mod_sum(j, "grapple_defense"))
    }

    /// abilities.Turn.entangle: the entangled condition, or a grapple by an
    /// effect, on j. A successful save negates it or leaves the partial
    /// condition; a grapple lands when the effect wins an opposed grapple
    /// check outright. The condition's attack and Dexterity penalties are
    /// modifiers of the record's group.
    fn entangle(&mut self, i: usize, j: usize, e: &Value, saved: bool) -> R<()> {
        if saved && e.get("partial").is_none() {
            return Ok(());
        }
        let group = e.get("group").cloned().unwrap_or(json!("entangle"));
        let left = if e.get("zone").is_some() { Value::Null } else { e.get("rounds").cloned().unwrap_or(Value::Null) };
        let mut record = Map::new();
        if let Some(g) = e.get("grapple") {
            let Some(bonus) = g.as_i64() else {
                return unsupported("entangle grapple");
            };
            let x = self.die(20)? + bonus;
            let y = self.die(20)? + self.grapple_defense(j)?;
            self.event(json!({"actor": i, "contest": "entangle", "target": j, "total": x, "opposed": y}));
            if x <= y {
                return Ok(());
            }
            record.insert("grapple".into(), g.clone());
            if let Some(p) = e.get("pulse") {
                record.insert("pulse".into(), p.clone());
            }
        } else {
            let partial = if saved { e.get("partial") } else { None };
            let pick = |k: &str| partial.and_then(|p| p.get(k)).or(e.get(k)).cloned();
            record.insert("anchored".into(), pick("anchored").unwrap_or(json!(false)));
            if let Some(x) = pick("escape") {
                record.insert("escape".into(), x);
            }
        }
        record.insert("group".into(), group.clone());
        record.insert("left".into(), left.clone());
        record.insert("source".into(), json!(i));
        if let Some(z) = e.get("zone") {
            record.insert("zone".into(), z.clone());
        }
        let grapple = record.contains_key("grapple");
        let anchored = grapple || record.get("anchored") == Some(&json!(true));
        if self.s["units"][j].get("dreams").is_none() && !self.entangled_first.contains(&j) {
            self.entangled_first.push(j);
        }
        if self.entangle_removed.contains(&j) && !self.entangled_last.contains(&j) {
            self.entangled_last.push(j);
        }
        self.s["units"][j]["entangled"] = Value::Object(record);
        self.event(json!({"actor": i, "target": j, "effect": "entangle", "group": group, "anchored": anchored, "rounds": left}));
        if !grapple {
            // A card without a Dexterity score takes the penalty on its
            // stand-in (dex_stand_in); with neither, it is recorded as not
            // applied and the rest stands.
            for (stat, value) in [("accuracy", -2), ("dex", -4)] {
                let mut m = json!({"op": "mod", "target": "other", "stat": stat, "value": value, "group": group,
                                   "until": "encounter", "stack": true});
                let card = &self.sheets[j]["card"];
                if stat == "dex" && !card.get("attributes").and_then(|a| a.get("dex")).is_some_and(is_int) {
                    if dex_stand_in(card).is_none() {
                        self.event(json!({"actor": i, "target": j, "effect": "mod", "stat": stat, "not_applied": MISSING_SCORE}));
                        continue;
                    }
                    m["_stand_in"] = json!(true);
                }
                self.effect(i, &m)?;
            }
        }
        Ok(())
    }

    /// abilities.Turn.escapable: held, or entangled with a way out.
    fn escapable(&self, k: usize) -> bool {
        let u = &self.s["units"][k];
        u.get("held_by").is_some()
            || u.get("entangled").is_some_and(|r| r.get("grapple").is_some() || r.get("escape").is_some_and(truthy))
    }

    /// abilities.Turn.escape_bonus: Strength with its check modifiers, Escape
    /// Artist (the sheet's total, untrained the Dexterity modifier) with its
    /// skill modifiers, or a grapple check.
    fn escape_bonus(&self, j: usize, k: &str) -> R<i64> {
        match k {
            "str" => Ok(self.ability_mod(j, "str") + self.ability(j, "str")? + self.check_mod(j, "str")),
            "escape_artist" => {
                let total = match self.sheet_skill(j, "Escape Artist")? {
                    Some(t) => t,
                    None => self.ability_mod(j, "dex"),
                };
                Ok(total + self.ability(j, "dex")? + self.skill_mod(j, "escape_artist"))
            }
            _ => self.grapple_defense(j),
        }
    }

    /// abilities.Turn.escape: from a grapple by an effect, an opposed grapple
    /// check j wins outright; otherwise one d20 on the listed check with the
    /// best margin over its DC (ties to the earlier of ESCAPES).
    fn escape(&mut self, j: usize) -> R<()> {
        let Some(r) = self.s["units"][j].get("entangled").cloned() else {
            return unsupported("release without a hold");
        };
        if let Some(g) = r.get("grapple") {
            let Some(g) = g.as_i64() else {
                return unsupported("entanglement record");
            };
            let x = self.die(20)? + self.grapple_defense(j)?;
            let y = self.die(20)? + g;
            self.event(json!({"actor": j, "escape": x, "opposed": y}));
            if x > y {
                self.end_entangle(j)?;
            }
            return Ok(());
        }
        let mut best: Option<(&str, i64, i64)> = None;
        for k in ESCAPES {
            if let Some(dc) = r.get("escape").and_then(|x| x.get(k)).and_then(Value::as_i64) {
                let bonus = self.escape_bonus(j, k)?;
                if best.map_or(true, |(_, b, d)| bonus - dc > b - d) {
                    best = Some((k, bonus, dc));
                }
            }
        }
        let Some((k, bonus, dc)) = best else {
            return unsupported("release without a hold");
        };
        let total = self.die(20)? + bonus;
        self.event(json!({"actor": j, "escape": total, "dc": dc, "check": k}));
        if total >= dc {
            self.end_entangle(j)?;
        }
        Ok(())
    }

    /// abilities.Turn.end_entangle: the record and its modifiers go.
    fn end_entangle(&mut self, j: usize) -> R<()> {
        let r = self.s["units"][j].as_object_mut().and_then(|u| u.remove("entangled")).unwrap_or(Value::Null);
        if !self.entangle_removed.contains(&j) {
            self.entangle_removed.push(j);
        }
        let group = r["group"].clone();
        let mods = self.s["units"][j]["mods"].as_array().cloned().unwrap_or_default();
        self.s["units"][j]["mods"] = Value::Array(mods.into_iter().filter(|m| m["group"] != group).collect());
        self.sync_scores(j)?;
        self.event(json!({"actor": j, "entangle_ended": group}));
        Ok(())
    }

    /// abilities.Turn.entangle_tick: at the start of i's turn each
    /// entanglement it laid counts down, or ends with its area, and each
    /// grapple by an effect makes its grapple check, applying its pulse on a
    /// success; creatures in index order.
    /// On an absent turn the durations run out but no grapple check is made.
    fn entangle_tick(&mut self, i: usize, absent: bool) -> R<()> {
        for j in 0..self.n {
            let Some(r) = self.s["units"][j].get("entangled").cloned() else {
                continue;
            };
            if r["source"].as_u64() != Some(i as u64) || self.done() || !self.present(j) {
                continue;
            }
            let ended = if let Some(z) = r.get("zone") {
                let end = z
                    .as_u64()
                    .and_then(|z| self.s.get("zones").and_then(|l| l.get(z as usize)))
                    .and_then(|z| z.get("end"))
                    .and_then(Value::as_i64);
                let Some(end) = end else {
                    return unsupported("entanglement zone");
                };
                end < self.round
            } else if let Some(left) = r["left"].as_i64() {
                self.s["units"][j]["entangled"]["left"] = json!(left - 1);
                left - 1 == 0
            } else {
                false
            };
            if ended {
                self.end_entangle(j)?;
                continue;
            }
            if let Some(pulse) = r.get("pulse").filter(|_| !absent) {
                let Some(g) = r["grapple"].as_i64() else {
                    return unsupported("entanglement record");
                };
                let x = self.die(20)? + g;
                let y = self.die(20)? + self.grapple_defense(j)?;
                self.event(json!({"actor": i, "contest": "entangle", "target": j, "total": x, "opposed": y}));
                if x > y {
                    let old = self.pair;
                    self.pair = Some((i, j));
                    let done = self.effect(i, pulse);
                    self.pair = old;
                    done?;
                }
            }
        }
        Ok(())
    }

    /// abilities.Turn.afflict: damage over time on j. A successful save
    /// negates it or leaves saved_rounds; one record per group.
    fn afflict(&mut self, i: usize, j: usize, e: &Value, saved: bool) -> R<()> {
        let rounds = match e.get("rounds") {
            None => Value::Null,
            Some(n) if n.as_i64().is_some_and(|n| n >= 0) => n.clone(),
            Some(_) => return unsupported("damage over time rounds"),
        };
        let ends = e.get("ends").cloned();
        let value = e.get("value").cloned().unwrap_or(Value::Null);
        let kind = e.get("kind").cloned().unwrap_or(Value::Null);
        let group = e.get("group").cloned().unwrap_or(json!("dot"));
        let now = e.get("now").cloned().unwrap_or(json!(false));
        let burning = e.get("burning") == Some(&json!(true));
        if e.get("burning").is_some_and(|b| b != &json!(true))
            || (burning && (!rounds.is_null() || ends.is_some() || e.get("saved_rounds").is_some()))
        {
            return unsupported("damage over time effect");
        }
        if !(is_int(&value) || value.is_string())
            || !kind.as_str().is_some_and(|k| !k.is_empty())
            || !group.as_str().is_some_and(|g| !g.is_empty())
            || !now.is_boolean()
            || (rounds.is_null() && ends.is_none() && !burning)
            || ends.as_ref().is_some_and(|x| !ending_save(x))
            || e.get("saved_rounds").is_some_and(|n| n.as_i64().is_none())
        {
            return unsupported("damage over time effect");
        }
        let rounds = if saved {
            match e.get("saved_rounds") {
                None => return Ok(()),
                Some(n) => n.clone(),
            }
        } else {
            rounds
        };
        let mut record = json!({"source": i, "group": group, "value": value, "kind": kind, "left": rounds});
        if let Some(x) = ends {
            record["ends"] = x;
        }
        if burning {
            record["burning"] = json!(true);
        }
        let unit = self.s["units"][j].as_object_mut().expect("validated unit");
        let mut dots: Vec<Value> = unit
            .remove("dots")
            .and_then(|d| d.as_array().cloned())
            .unwrap_or_default()
            .into_iter()
            .filter(|r| r["group"] != group)
            .collect();
        if rounds.is_null() || rounds.as_i64().is_some_and(|n| n > 0) {
            dots.push(record);
        }
        if !dots.is_empty() {
            unit.insert("dots".into(), Value::Array(dots));
        }
        self.event(json!({"actor": i, "target": j, "effect": "dot", "group": group, "rounds": rounds}));
        if now == json!(true) {
            self.effect(i, &json!({"op": "energy", "target": "other", "value": value, "kind": kind}))?;
        }
        Ok(())
    }

    /// abilities.Turn.dot_tick: at the start of j's turn each record rolls
    /// its ending save, then deals its packet as the source's energy and
    /// counts down, source and target paired (roster.Turn.paired).
    fn dot_tick(&mut self, j: usize) -> R<()> {
        let dots = self.s["units"][j].as_object_mut().and_then(|u| u.remove("dots"));
        let mut keep = Vec::new();
        for record in dots.and_then(|d| d.as_array().cloned()).unwrap_or_default() {
            if self.done() || !self.present(j) {
                keep.push(record);
                continue;
            }
            let source = record["source"].as_u64().map(|s| s as usize).filter(|&s| s < self.ids.len());
            let Some(source) = source else {
                return unsupported("damage over time source");
            };
            let old = self.pair;
            self.pair = Some((source, j));
            if let Some(ends) = record.get("ends") {
                let kind = ends["save"].as_str().unwrap_or("").to_string();
                let dc = ends["dc"].as_i64().unwrap_or(0);
                let ended = self.save(j, &kind, dc, &[]);
                match ended {
                    Err(err) => {
                        self.pair = old;
                        return Err(err);
                    }
                    Ok(true) => {
                        self.pair = old;
                        self.event(json!({"actor": j, "dot_ended": record["group"]}));
                        continue;
                    }
                    Ok(false) => {}
                }
            }
            let left = record["left"].as_i64().map(|n| n - 1);
            self.event(json!({"actor": j, "dot": record["group"], "source": source, "left": left}));
            let packet = json!({"op": "energy", "target": "other", "value": record["value"], "kind": record["kind"]});
            let dealt = self.effect(source, &packet);
            if dealt.is_err() {
                self.pair = old;
            }
            dealt?;
            // abilities.Turn.dot_tick: a fire that is put out ends.
            if record.get("burning") == Some(&json!(true)) && !self.done() && self.present(j) {
                let out = self.on_fire(j);
                if out.is_err() {
                    self.pair = old;
                }
                if out? {
                    self.pair = old;
                    self.event(json!({"actor": j, "dot_ended": record["group"]}));
                    continue;
                }
            }
            self.pair = old;
            if left.map_or(true, |n| n > 0) {
                let mut next = record.clone();
                next["left"] = json!(left);
                keep.push(next);
            }
        }
        let unit = self.s["units"][j].as_object_mut().expect("validated unit");
        if let Some(added) = unit.remove("dots").and_then(|d| d.as_array().cloned()) {
            keep.extend(added);
        }
        if !keep.is_empty() {
            unit.insert("dots".into(), Value::Array(keep));
        }
        Ok(())
    }

    /// abilities.Turn.retest_tick: each pending RETEST rolls again; a pass
    /// removes the modifier groups its failure left.
    fn retest_tick(&mut self, j: usize) -> R<()> {
        let pending = self.s["units"][j].as_object_mut().and_then(|u| u.remove("retests"));
        let mut keep = Vec::new();
        for record in pending.and_then(|d| d.as_array().cloned()).unwrap_or_default() {
            if self.done() || !self.present(j) {
                keep.push(record);
                continue;
            }
            let kind = record.get("kind").and_then(Value::as_str).map(str::to_string);
            let lost_sight = kind.as_deref() == Some("unsettling")
                && record["source"].as_u64()
                    .is_some_and(|i| i < self.n as u64 && !self.sees_with_senses(j, i as usize, false));
            let (event, success) = if lost_sight {
                (json!({"actor": j, "retest_ended": record["groups"][0], "reason": "lost sight"}), true)
            } else {
                let stat = record["stat"].as_str().unwrap_or("").to_string();
                let style = record["dos"].as_str().unwrap_or("tens").to_string();
                let modifier = record["modifier"].as_i64().unwrap_or(0);
                let mut event = json!({"actor": j, "tester": j, "test": stat, "retest": record["groups"][0]});
                if let Some(kind) = &kind {
                    event["kind"] = json!(kind);
                }
                let (success, _, _) = self.d100_roll(j, &stat, kind.as_deref(), modifier, &style, &mut event, "", 101)?;
                (event, success)
            };
            self.event(event);
            if success {
                let groups = record["groups"].as_array().cloned().unwrap_or_default();
                let mods = self.s["units"][j]["mods"].as_array().cloned().unwrap_or_default();
                let kept: Vec<Value> = mods.into_iter().filter(|m| !groups.contains(&m["group"])).collect();
                self.s["units"][j]["mods"] = Value::Array(kept);
                self.sync_scores(j)?;
            } else {
                keep.push(record);
            }
        }
        let unit = self.s["units"][j].as_object_mut().expect("validated unit");
        if let Some(added) = unit.remove("retests").and_then(|d| d.as_array().cloned()) {
            keep.extend(added);
        }
        if !keep.is_empty() {
            unit.insert("retests".into(), Value::Array(keep));
        }
        Ok(())
    }

    /// abilities.Turn.save: the pre-save window, a substitute, the d20 with
    /// sovereignty's favour, then the save window's pass or reroll.
    fn save(&mut self, j: usize, k: &str, dc: i64, contexts: &[Value]) -> R<bool> {
        let sheets = Rc::clone(&self.sheets);
        let card = &sheets[j]["card"];
        let ability = match k {
            "fort" => "con",
            "ref" => "dex",
            _ => "wis",
        };
        let mut bonus = card["saves"][k].as_i64().unwrap_or(0) + self.mod_sum(j, k) + self.ability(j, ability)?;
        if k == "ref" {
            bonus += self.warblade_bonus(j, "Battle Clarity");
        }
        let mut tags: Vec<&Value> = Vec::new();
        for c in contexts {
            if !tags.contains(&c) {
                tags.push(c);
            }
        }
        for tag in tags {
            bonus += tag.as_str().and_then(|t| card.get("save_context")?.get(t)?.get(k)?.as_i64()).unwrap_or(0);
        }
        let old = std::mem::replace(&mut self.window, Map::new());
        self.window.insert("save_type".into(), json!(k));
        self.fire(j, "pre_save", None)?;
        let substitute = self.window.get("substitute").and_then(Value::as_i64);
        bonus += self.window.get("save_bonus").and_then(Value::as_i64).unwrap_or(0);
        self.window = old;
        if let Some(sub) = substitute {
            let x = self.die(20)?;
            self.event(json!({"actor": j, "substitute": k, "roll": x, "bonus": sub, "dc": dc}));
            return Ok(self.op("d20_check", json!({"raw": x, "total": x + sub, "target": dc, "natural": false}))? == json!(true));
        }
        let fear_favor = contexts.iter().any(|c| c == &json!("fear")) && self.mod_sum(j, "test_reroll.fear") > 0;
        if self.save_test(j, k, bonus, dc, fear_favor)? {
            return Ok(true);
        }
        let old = std::mem::replace(&mut self.window, Map::new());
        self.fire(j, "save", None)?;
        let pass = self.window.get("pass") == Some(&json!(true));
        let reroll = self.window.get("reroll") == Some(&json!(true));
        let result = pass || (reroll && self.save_test(j, k, bonus, dc, fear_favor)?);
        self.window = old;
        Ok(result)
    }

    fn save_test(&mut self, j: usize, k: &str, bonus: i64, dc: i64, fear_favor: bool) -> R<bool> {
        let mut x = self.die(20)?;
        let other = self.other(j);
        let favor = ((self.mod_sum(j, "sovereignty") != 0) || fear_favor) as i64
            - other.map_or(0, |o| (self.mod_sum(o, "sovereignty") != 0) as i64);
        if favor != 0 {
            let y = self.die(20)?;
            x = if favor > 0 { x.max(y) } else { x.min(y) };
        }
        self.event(json!({"actor": j, "save": k, "roll": x, "bonus": bonus, "dc": dc}));
        Ok(self.op("d20_check", json!({"raw": x, "total": x + bonus, "target": dc, "natural": true}))? == json!(true))
    }

    /// abilities.Turn.survive: a survival pool holds the creature at 1 HP;
    /// otherwise a lethal trigger (roster.Turn.lethal_trigger).
    fn survive(&mut self, j: usize) -> R<()> {
        let sheets = Rc::clone(&self.sheets);
        let card = &sheets[j]["card"];
        if let Some(pool) = card.get("survival_pool").and_then(Value::as_str) {
            if self.ni(j, "hp") <= 0 && self.left(j, pool) > 0 {
                let left = self.left(j, pool);
                self.set_left(j, &pool, json!(left - 1));
                let mut event = json!({"actor": j, "survival": pool, "prevented_endpoint": self.ni(j, "hp")});
                if let Some(source) = card["pools"][pool].get("reset_source").filter(|s| truthy(s)) {
                    event["source"] = source.clone();
                }
                self.event(event);
                self.set_nat(j, "hp", json!(1));
            }
        }
        if self.ni(j, "hp") <= 0 {
            let mut available = Vec::new();
            for (name, spec) in card.get("lethal_triggers").and_then(Value::as_object).cloned().unwrap_or_default() {
                if self.left(j, spec["pool"].as_str().unwrap_or("")) > 0 {
                    available.push((name, spec));
                }
            }
            if available.is_empty() {
                return Ok(());
            }
            if available.len() > 1 {
                return reject("multiple lethal triggers need explicit ordering");
            }
            let (name, spec) = available.remove(0);
            let omitted = self.s["actors"][j].get("omitted_lethal_triggers").and_then(|o| o.get(&name)).cloned();
            if let Some(reason) = omitted {
                self.event(json!({"actor": j, "lethal_trigger_omitted": name, "reason": reason,
                                  "source": spec["source"]}));
                return Ok(());
            }
            self.lethal_trigger(j, &name, &spec)?;
        }
        Ok(())
    }

    /// roster.Turn.relocate: a planar move of `j`, unless a worn
    /// displacement protection holds it in place. No dice, no movement.
    fn relocate(&mut self, i: usize, j: usize, e: &Value) -> R<bool> {
        let shaped = e.get("destination").and_then(Value::as_array).is_some_and(|d| d.len() == 3 && d.iter().all(Value::is_number))
            && e.get("boundary") == Some(&json!("planar"))
            && e.get("destination_plane").and_then(Value::as_str).is_some_and(|p| !p.trim().is_empty())
            && e.get("voluntary").map_or(true, Value::is_boolean)
            && e.get("bypass_protection").map_or(true, |b| b.as_str().is_some_and(|b| !b.trim().is_empty()));
        if !shaped {
            return unsupported("relocation record");
        }
        let origin = self.s["actors"][j]["position"].clone();
        let origin_plane = self.plane(j);
        let destination = e["destination"].clone();
        let destination_plane = e["destination_plane"].clone();
        if !(e["boundary"] == json!("planar") && destination_plane != origin_plane) {
            return reject("planar relocation must cross a plane boundary");
        }
        let bypass = e.get("bypass_protection").cloned().unwrap_or(Value::Null);
        let voluntary = e.get("voluntary").cloned().unwrap_or(json!(false));
        if voluntary != json!(true) {
            let specs = match self.sheets[j]["card"].get("displacement_protections") {
                None => vec![],
                Some(Value::Array(l)) => l.clone(),
                Some(_) => return unsupported("displacement protection record"),
            };
            if !specs.iter().all(|p| {
                p.get("boundary").is_some()
                    && p.get("bypass").is_some_and(Value::is_array)
                    && p.get("item").is_some()
                    && p.get("source").is_some()
            }) {
                return unsupported("displacement protection record");
            }
            let found = specs
                .into_iter()
                .find(|p| p["boundary"] == e["boundary"] && !p["bypass"].as_array().is_some_and(|l| l.contains(&bypass)));
            if let Some(p) = found {
                self.event(json!({"actor": j, "protected_displacement": p["item"], "boundary": e["boundary"],
                                  "attempted_by": i, "source": p["source"]}));
                return Ok(false);
            }
        }
        self.s["actors"][j]["position"] = destination.clone();
        self.s["actors"][j]["plane"] = destination_plane.clone();
        self.event(json!({"actor": i, "target": j, "relocated": self.ids[j], "origin": origin,
                          "destination": destination, "origin_plane": origin_plane,
                          "destination_plane": destination_plane, "voluntary": voluntary,
                          "bypass_protection": bypass}));
        Ok(true)
    }

    /// roster.Turn.lethal_trigger once the omission is ruled out: spend the
    /// pool, stabilize, roll the burst, then save and damage each bound
    /// target on the source's plane and in range. The kernel has no terrain,
    /// so that check passes.
    fn lethal_trigger(&mut self, j: usize, name: &str, spec: &Value) -> R<()> {
        let Some(binding) = self.s["actors"][j].get("lethal_bindings").and_then(|b| b.get(name)).cloned() else {
            return reject(format!("lethal trigger requires scene binding: {name}"));
        };
        let pool = spec["pool"].as_str().unwrap_or("").to_string();
        let left = self.left(j, &pool);
        self.set_left(j, &pool.as_str(), json!(left - 1));
        self.set_nat(j, "hp", spec["stabilize"].clone());
        let burst = self.roll(spec["burst"].as_str().unwrap_or(""))?;
        let radius = spec["radius"].as_f64().unwrap_or(0.0);
        let ids: Vec<String> = (0..self.n).map(|k| self.s["actors"][k]["id"].as_str().unwrap_or("").to_string()).collect();
        let targets: Vec<String> = if binding["targets"] == "burst" {
            ids.iter().filter(|x| **x != ids[j]).cloned().collect()
        } else {
            binding["targets"].as_array().into_iter().flatten().filter_map(Value::as_str).map(String::from).collect()
        };
        let (save, dc) = (binding["save"].as_str().unwrap_or("").to_string(), binding["dc"].as_i64().unwrap_or(0));
        let success = binding["success"].as_str().unwrap_or("").to_string();
        let odd_to = binding["odd_to"].clone();
        let (mut affected, mut excluded) = (Vec::new(), Vec::new());
        let old = self.pair;
        for target in targets {
            let Some(k) = ids.iter().position(|x| *x == target) else {
                self.pair = old;
                return reject(format!("invalid lethal trigger target {target}"));
            };
            if (k != j && !self.present(k))
                || !self.same_plane(j, k)
                || self.dist(j, k) > radius
                || !self.clear(&self.s["actors"][j]["position"], &self.s["actors"][k]["position"], &["solid", "barrier"])
            {
                excluded.push(json!(target));
                continue;
            }
            if self.sheets[k]["card"]["saves"].get(&save).is_none() {
                self.pair = old;
                return reject("missing lethal target save");
            }
            self.pair = Some((j, k));
            let saved = match self.save(k, &save, dc, &[]) {
                Ok(v) => v,
                Err(err) => {
                    self.pair = old;
                    return Err(err);
                }
            };
            let mut evade = false;
            let mut halve = saved;
            if success == "half" && save == "ref" && !self.evasion_blocked(k) {
                let improved = self.mod_sum(k, "improved_evasion") > 0;
                evade = saved && (improved || self.mod_sum(k, "evasion") > 0);
                halve = saved || improved;
            }
            if evade {
                self.event(json!({"actor": k, "effect": "evasion", "value": 0}));
            } else if !(saved && success == "negate") {
                let total = burst / if halve { 2 } else { 1 };
                for kind in spec["kinds"].as_array().cloned().unwrap_or_default() {
                    let value = total / 2 + if kind == odd_to { total % 2 } else { 0 };
                    if value == 0 {
                        continue;
                    }
                    let e = json!({"op": "energy", "target": "other", "kind": kind, "value": value});
                    if let Err(err) = self.base_effect(j, &e, "energy") {
                        self.pair = old;
                        return Err(err);
                    }
                }
            }
            affected.push(json!(target));
        }
        self.pair = old;
        self.event(json!({"actor": j, "lethal_trigger": name, "burst": burst, "success": success, "odd_to": odd_to,
                          "pool": pool, "radius": spec["radius"], "save": save, "dc": dc, "affected": affected,
                          "excluded": excluded, "stabilized": spec["stabilize"], "source": spec["source"]}));
        Ok(())
    }

    /// abilities.Turn.profile (after roster.Turn.profile ends ordinary
    /// invisibility and checks the dream), one swing per offset, each
    /// through fused_round.resolve_strike and its hooks.
    fn profile(&mut self, i: usize, e: &Value, opportunity: bool) -> R<()> {
        let Some(j) = self.other(i) else {
            return unsupported("profile without a target");
        };
        if let Some(sv) = e.get("scale_vs").cloned() {
            // abilities SCALE_VS: the multiplier against a target listing the immunity.
            let mut e = e.clone();
            e.as_object_mut().map(|o| o.remove("scale_vs"));
            let immune = self.sheets[j]["card"].get("effect_immunities").and_then(Value::as_array)
                .is_some_and(|tags| tags.contains(&sv["immunity"]));
            if immune {
                e["scale"] = sv["scale"].clone();
            }
            return self.profile(i, &e, opportunity);
        }
        // abilities PINNED: -20 to Ballistic Skill Tests.
        let pinned_e;
        let e = if truthy(&e["ranged"]) && self.mod_sum(i, "pinned") > 0 {
            let mut x = e.clone();
            x["accuracy"] = json!(x["accuracy"].as_i64().unwrap_or(0) + PINNED_ACCURACY);
            pinned_e = x;
            &pinned_e
        } else {
            e
        };
        // abilities 40K CRITICAL DAMAGE: Blind -30 WS; a useless weapon arm -20 WS.
        let blind_e;
        let e = if !truthy(&e["ranged"]) && self.mod_sum(i, "blinded") > 0 {
            let mut x = e.clone();
            // abilities BLIND_PENALTY: Blind Fighting makes it -15.
            let penalty = if self.mod_sum(i, "blind_fighting") >= 1 { -15 } else { -30 };
            x["accuracy"] = json!(x["accuracy"].as_i64().unwrap_or(0) + test_modifier_d20(penalty));
            blind_e = x;
            &blind_e
        } else {
            e
        };
        let arm_e;
        let e = if self.mod_sum(i, "arm_useless") > 0
            && e["requires_limb"] == json!("Arm/Weapon Hand")
            && self.sheets[i]["card"]["blood_for_the_blood_god"] != json!("damage")
        {
            let mut x = e.clone();
            x["accuracy"] = json!(x["accuracy"].as_i64().unwrap_or(0) + test_modifier_d20(-20));
            arm_e = x;
            &arm_e
        } else {
            e
        };
        self.end_ordinary_invisibility(i, "attack");
        if self.dream(i)["engaged"] != json!(true) && self.dream_rounds(i, j) >= 3 {
            self.set_dream(i, "active", json!(false));
        }
        if TYPE_FILTERS.iter().any(|k| e.get(*k).is_some()) {
            // abilities.Turn.profile: the opponent's creature type first.
            match self.creature_type_gate(j, e, true)? {
                None => {}
                Some(None) => return Ok(()),
                Some(Some(alt)) => return self.profile(i, &alt, opportunity),
            }
        }
        if e.get("requires_limb").is_some_and(|l| !l.is_null() && self.crippled(i, l)) {
            return Ok(());
        }
        for key in ["nightmare", "targeted"] {
            if e.get(key).is_some() {
                return unsupported(format!("profile key {key}"));
            }
        }
        let mut offsets = self.profile_offsets(i, e)?;
        if let Some(paid) = e.get("paid_slot").and_then(Value::as_str) {
            if self.left(i, paid) > 0 {
                let left = self.left(i, paid);
                self.set_left(i, &paid, json!(left - 1));
                offsets.insert(0, 0);
                self.event(json!({"actor": i, "paid_slot": paid}));
            }
        }
        let mut applied = false;
        let original_form = self.s["units"][i]["form"].clone();
        let saw_parry = std::mem::replace(&mut self.saw_parry, false);
        let result = self.profile_slots(i, j, e, &offsets, opportunity, &mut applied, &original_form);
        self.saw_parry = saw_parry;
        result
    }

    /// abilities.Turn.deathblow: creature j, just slain by a melee strike or
    /// a Stomp, strikes once with its card's deathblow ability before it falls.
    fn deathblow(&mut self, j: usize) -> R<()> {
        self.s["units"][j]["deathblow_used"] = json!(true);
        let card = &self.sheets[j]["card"];
        let name = card["deathblow"].as_str().unwrap_or_default();
        let Some(mut strike) = card["abilities"][name]["effects"].as_array().and_then(|fx| {
            fx.iter().find(|x| x["op"] == json!("profile") && x.get("ranged") != Some(&json!(true))).cloned()
        }) else {
            return unsupported("deathblow names no melee strike of the card");
        };
        if let Some(o) = strike.as_object_mut() {
            o.remove("offsets");
            o.remove("paid_slot");
        }
        let old_window = self.window.clone();
        let old_blow = std::mem::replace(&mut self.last_blow, true);
        let result = self.profile(j, &strike, false);
        self.window = old_window;
        self.last_blow = old_blow;
        result
    }

    #[allow(clippy::too_many_arguments)]
    fn profile_slots(&mut self, i: usize, j: usize, e: &Value, offsets: &[i64], opportunity: bool, applied: &mut bool, original_form: &Value) -> R<()> {
        for (slot, delta) in offsets.iter().copied().enumerate() {
            if *original_form != self.s["units"][i]["form"] {
                break;
            }
            if self.form(i).get("unbalanced") == Some(&json!(true)) {
                self.s["units"][i]["committed"] = json!(true);
            }
            // abilities DEATHBLOW: the falling creature strikes whatever has befallen it.
            if ((self.done() || self.disabled(i)) && !self.last_blow) || !self.present(j) {
                break;
            }
            self.later_offsets = offsets[slot + 1..].to_vec();
            if !self.swing(i, j, e, slot, delta, opportunity, applied)? {
                break;
            }
        }
        Ok(())
    }

    /// abilities.Turn.extra_hits (EXTRA_HITS): the hits a 40K burst,
    /// Twin-linked or Storm weapon adds to a strike that landed. A Degree of
    /// Success is ``per`` points of the d20 total over the AC; each extra hit
    /// rolls the weapon's damage again (dropped and proven dice, no Fury or
    /// critical) against the strike's DR, until the target falls.
    fn extra_hits(&mut self, j: usize, e: &Value, x: &mut Map<String, Value>, bonus: i64, dr: i64, sides: i64,
                  dodged: Option<i64>) -> R<()> {
        let spec = &e["extra_hits"];
        let margin = (x["d20_total"].as_i64().unwrap_or(0) - x["target_ac"].as_i64().unwrap_or(0)).max(0);
        let per = spec["per"].as_i64().unwrap_or(0);
        let mut n = if per > 0 { spec["max"].as_i64().unwrap_or(0).min(margin / per) } else { 0 };
        if spec["twin"] == json!(true) && margin >= TWIN_LINKED_MARGIN {
            n += 1;
        }
        if spec["storm"] == json!(true) {
            n = 2 * (n + 1) - 1;
        }
        // abilities DODGE_BURST: a successful Dodge negated the first hit
        // and one more for each Degree.
        if let Some(d) = dodged {
            x.insert("dodged_hits".into(), json!((n + 1).min(d + 1)));
            n = (n - d).max(0);
        }
        let Some((count, _, dice_mod)) = parse_dice(e["dice"].as_str().unwrap_or("")) else {
            return unsupported("profile dice");
        };
        let scale = e.get("scale").and_then(Value::as_i64).unwrap_or(1);
        let mut hits = Vec::new();
        for _ in 0..n {
            if self.ni(j, "hp") <= 0 {
                break;
            }
            let mut rolls = Vec::new();
            for _ in 0..count {
                rolls.push(self.die(sides)?);
            }
            let mut total = rolls.iter().sum::<i64>() + dice_mod + bonus;
            let mut record = Map::new();
            if let Some(k) = e.get("drop_lowest").and_then(Value::as_i64).filter(|k| *k > 0) {
                let before: i64 = rolls.iter().sum();
                for _ in 0..k {
                    rolls.push(self.die(sides)?);
                }
                let mut dropped = Vec::new();
                for _ in 0..k {
                    let low = *rolls.iter().min().unwrap_or(&0);
                    let at = rolls.iter().position(|r| *r == low).unwrap_or(0);
                    dropped.push(rolls.remove(at));
                }
                total += rolls.iter().sum::<i64>() - before;
                record.insert("dropped_dice".into(), json!(dropped));
            }
            if let Some(p) = e.get("proven").and_then(Value::as_i64).filter(|p| *p > 0) {
                let before: i64 = rolls.iter().sum();
                for r in &mut rolls {
                    if *r < p {
                        *r = p;
                    }
                }
                total += rolls.iter().sum::<i64>() - before;
            }
            if let Some(p) = e.get("die_cap").and_then(Value::as_i64).filter(|p| *p > 0) {
                let before: i64 = rolls.iter().sum();
                for r in &mut rolls {
                    *r = (*r).min(p);
                }
                total += rolls.iter().sum::<i64>() - before;
            }
            total *= scale;
            let armor = self.op("armor_damage", json!({"raw": total, "dr": dr, "ignores_armor": false, "multiplier": 1}))?;
            let mut damage = armor["final"].as_i64().unwrap_or(0);
            if self.mod_sum(j, "sovereignty") != 0 {
                damage = 0;
            }
            let taken = self.absorb(j, damage);
            let hp = self.op("damage", json!({"hp": self.ni(j, "hp"), "amount": taken}))?;
            self.set_nat(j, "hp", hp);
            record.insert("dmg_rolls".into(), json!(rolls));
            record.insert("raw".into(), json!(total));
            record.insert("dr".into(), armor["dr_applied"].clone());
            record.insert("damage".into(), json!(damage));
            hits.push(record);
        }
        if !hits.is_empty() {
            let added: i64 = hits.iter().map(|h| h["damage"].as_i64().unwrap_or(0)).sum();
            let dealt = x.get("damage_dealt").and_then(Value::as_i64).unwrap_or(0);
            x.insert("damage_dealt".into(), json!(dealt + added));
            x.insert("target_hp_after".into(), json!(self.ni(j, "hp")));
            x.insert("extra_hits".into(), Value::Array(hits.into_iter().map(Value::Object).collect()));
        }
        Ok(())
    }

    /// One slot of abilities.Turn.profile. False ends the profile.
    #[allow(clippy::too_many_arguments)]
    fn swing(&mut self, i: usize, j: usize, e: &Value, slot: usize, delta: i64, opportunity: bool, applied: &mut bool) -> R<bool> {
        let truthy = |v: Option<&Value>| v.is_some_and(crate::turn::truthy);
        let hp_before = self.ni(j, "hp");
        let (pool_before, soaked_before) = (self.temp_hp(j), self.soaked[j]);
        let ranged = e.get("ranged") == Some(&json!(true));
        let amount = match e.get("_cleave_exchange") {
            Some(x) => x.as_i64().unwrap_or(0),
            None => match self.s["units"][i].get_mut("power_attack") {
                // A per-swing declaration spends one amount per melee slot.
                Some(Value::Array(list)) => {
                    if !list.is_empty() && !ranged {
                        list.remove(0).as_i64().unwrap_or(0)
                    } else {
                        0
                    }
                }
                Some(v) => v.as_i64().unwrap_or(0),
                None => 0,
            },
        };
        // abilities.power_exchange: the attack penalty and the damage bonus.
        let (exchange, mut extra_damage) = if amount == 0 || ranged {
            (0, 0)
        } else {
            let pair = self.op("power_attack", json!({"amount": amount, "category": e.get("power_category")}))?;
            (pair[0].as_i64().unwrap_or(0), pair[1].as_i64().unwrap_or(0))
        };
        let substituted = e.get("check_bonus").is_some();
        let ambush = self.mod_sum(i, "ambush") != 0 && !substituted
            && !["spell", "touch", "damage_kind"].iter().any(|key| truthy(e.get(*key)))
            && self.declares_unaware(j, i);
        if substituted {
            extra_damage = 0;
        }
        // A declared rider (Stunning Fist) paid before the swing.
        let mut declaration = e.get("declare").filter(|d| !d.is_null()).cloned();
        // delay_stun: hold Stunning Fist for a later comparable attack while
        // no Parry has been seen and the pools can still pay for it.
        if let Some(d) = &declaration {
            let later = std::mem::take(&mut self.later_offsets);
            let delayed = d["name"] == json!("Stunning Fist")
                && self.s.get("delay_stun").and_then(Value::as_array).is_some_and(|l| l.contains(&json!(i)))
                && !self.saw_parry
                && later.iter().any(|x| *x >= delta)
                && d["cost"].as_object().is_some_and(|c| c.iter().all(|(k, n)| self.left(i, k) >= n.as_i64().unwrap_or(0)));
            if delayed {
                if self.trace {
                    self.event(json!({"actor": i, "withheld": "Stunning Fist", "reason": "later comparable attack", "slot": slot}));
                }
                declaration = None;
            }
        }
        if declaration.is_some() && self.adaptive[i] {
            let name = declaration.as_ref().map(|d| d["name"].clone()).unwrap_or(Value::Null);
            let unit = &self.s["units"][i];
            let assessed = unit.get("assessed").and_then(|a| a.get(j.to_string()));
            let observed = unit.get("observed_immunity").and_then(Value::as_array)
                .is_some_and(|o| o.contains(&json!([j, name])))
                || declaration.as_ref().is_some_and(|d| d.get("immunity") == Some(&json!("stun")))
                    && assessed.is_some_and(|a| {
                        truthy(a.get("critical"))
                            || a["immunities"].as_array().is_some_and(|l| l.contains(&json!("stun")))
                    });
            if observed {
                if self.trace {
                    self.event(json!({"actor": i, "withheld": name, "reason": "known immunity on this target"}));
                }
                declaration = None;
            }
        }
        let mut declared: Option<usize> = None;
        if let Some(d) = &declaration {
            let cost = d["cost"].as_object().cloned().unwrap_or_default();
            if cost.iter().all(|(k, n)| self.left(i, k) >= n.as_i64().unwrap_or(0)) {
                for (k, n) in &cost {
                    let left = self.left(i, k);
                    self.set_left(i, &k, json!(left - n.as_i64().unwrap_or(0)));
                }
                self.event(json!({"actor": i, "ability": d["name"], "time": "declare", "cost": d["cost"],
                                  "result": "no trigger"}));
                declared = Some(self.events.len() - 1);
            }
        }
        // Dream Knowledge: the first swing of the round tests the target's
        // Will (DC 22); a success teaches the dreamer its defences.
        let turns = self.s["units"][i]["turns"].clone();
        let dream = self.dream(i);
        if dream["active"] == json!(true) && i == self.i && dream["round"] != turns {
            let adapted = self.save(j, "will", 22, &[])?;
            let loss = self.sheets[j]["card"].get("dex_denial_loss").and_then(Value::as_i64).unwrap_or(0);
            let used = dream["used"].as_i64().unwrap_or(0) + 1;
            let precision = adapted && loss > 0;
            for (key, v) in [("engaged", json!(true)), ("learned", json!(adapted)), ("used", json!(used)),
                             ("round", turns.clone()), ("precision", json!(precision))] {
                self.set_dream(i, key, v);
            }
            self.event(json!({"actor": i, "dream_round": used, "adapted": adapted, "precision": precision}));
        }
        let sheets = Rc::clone(&self.sheets);
        let card = &sheets[j]["card"];
        let unit: Value = {
            let u = &self.s["units"][j];
            let mut m = Map::new();
            for key in ["dodge_target", "expertise", "prone", "flat_footed"] {
                if let Some(v) = u.get(key) {
                    m.insert(key.into(), v.clone());
                }
            }
            Value::Object(m)
        };
        let mods: Vec<Value> = self.s["units"][j]["mods"].as_array().cloned().unwrap_or_default();
        let base = if e.get("touch") == Some(&json!(true)) {
            match card.get("touch").and_then(Value::as_i64) {
                Some(t) => t,
                None => return unsupported("touch AC"),
            }
        } else {
            self.ni(j, "ac")
        };
        let stunned = mods.iter().any(|m| m["group"] == json!("stun.skip"));
        let mut denied = if stunned || self.learned_against(j) {
            card.get("dex_denial_loss").and_then(Value::as_i64).unwrap_or(0)
        } else {
            0
        };
        if stunned {
            denied = denied.max(card.get("stunned_dex_loss").and_then(Value::as_i64).unwrap_or(0));
        }
        let loses_dodge = stunned || denied != 0;
        let mut dodge_bonus = (unit.get("dodge_target") == Some(&json!(i))) as i64;
        let mut mobility = None;
        if opportunity && !loses_dodge {
            mobility = self.feat_receipt(j, "mobility")?;
            if mobility.is_some() {
                dodge_bonus += 4;
            }
        }
        let haste_ac = |m: &Value| m["stat"] == json!("ac") && matches!(m["group"].as_str(), Some("haste.ac" | "pearl"));
        if loses_dodge {
            dodge_bonus = -mods.iter().filter(|m| haste_ac(m)).filter_map(|m| m["value"].as_i64()).sum::<i64>();
        } else {
            dodge_bonus += unit.get("expertise").and_then(Value::as_i64).unwrap_or(0);
        }
        let cunning = self.cunning(i, j, e);
        // A prone defender: +4 against ranged attacks, -4 against melee.
        let prone = if unit.get("prone") == Some(&json!(true)) {
            if e.get("ranged").is_some_and(crate::turn::truthy) { 4 } else { -4 }
        } else {
            0
        };
        let dex_ac = dex_ac_delta(card, &json!(mods), loses_dodge)?;
        let mut ac = base + self.mod_sum(j, "ac") + dex_ac + dodge_bonus - denied + prone;
        if let Some(pierce) = e.get("armour_piercing").and_then(Value::as_i64) {
            // abilities ARMOUR_PIERCING: off the target's armour, never its touch AC.
            if e.get("touch") != Some(&json!(true)) {
                let whole = card.get("ac").and_then(Value::as_i64).unwrap_or(0);
                let armour = card.get("armor_bonus").and_then(Value::as_i64).unwrap_or_else(|| {
                    whole - card.get("touch").and_then(Value::as_i64).unwrap_or(whole)
                });
                ac -= pierce.min(armour).max(0);
            }
        }
        let old_window = std::mem::replace(&mut self.window, Map::new());
        let dex_denied = self.dex_denied(j, loses_dodge);
        self.window.insert("ac".into(), json!(ac));
        self.window.insert("ranged".into(), json!(ranged));
        self.window.insert("deflectable".into(), e.get("deflectable").cloned().unwrap_or(json!(false)));
        self.window.insert("loses_dodge".into(), json!(dex_denied));
        // abilities.py: a melee-only reaction (a parrying Blocking spell)
        // may answer the before window.
        self.window.insert("melee_contact".into(), json!(!ranged));

        let form_j = self.form(j);
        let phase = self.mod_sum(j, "phase").max(form_j.get("phase").and_then(Value::as_i64).unwrap_or(0));
        let ladder: Vec<i64> = self.sheets[i]["card"].get("fatigue_attack_ladder").and_then(Value::as_array)
            .map(|l| l.iter().filter_map(Value::as_i64).collect()).unwrap_or_else(|| vec![0]);
        let fatigue = self.s["units"][i]["fatigue"].as_i64().unwrap_or(0).max(0) as usize;
        let penalty = if e.get("fatigue_exempt") == Some(&json!(true)) || ladder.is_empty() {
            0
        } else {
            ladder[fatigue.min(ladder.len() - 1)]
        };
        let distance = self.distance(i);
        let close = (e.get("point_blank") == Some(&json!(true)) && distance <= 30.0) as i64;
        let beyond_close = e.get("close_range").and_then(Value::as_f64).is_some_and(|r| distance > r);
        // Firing into melee: -4, removed by a passing Precise Shot receipt
        // (abilities.Turn.feat_receipt keeps an empty hash as a receipt).
        let into_melee = e.get("shoot_into_melee") == Some(&json!(true)) && self.engaged(i, j);
        let mut precise = Value::Null;
        let melee_penalty = if into_melee && e.get("precise_shot") == Some(&json!(false)) {
            4
        } else if into_melee {
            let row = self.sheets[i].get("feat_checks").and_then(Value::as_array).and_then(|rows| {
                rows.iter().find(|r| {
                    r["name"].as_str().is_some_and(|n| n.to_lowercase() == "precise shot") && r["status"] == json!("pass")
                })
            }).cloned();
            match row.map(|r| r.get("sha256").cloned()) {
                None => 4,
                Some(Some(Value::String(h))) => {
                    precise = json!(h);
                    0
                }
                Some(_) => return unsupported("feat receipt without a hash"),
            }
        } else {
            0
        };
        let expertise = self.s["units"][i].get("expertise").and_then(Value::as_i64).unwrap_or(0);
        let accuracy = e["accuracy"].as_i64().unwrap_or(0);
        let strength_damage = if substituted { 0 } else { self.ability_damage(i, e)? + self.characteristic_damage(i, e)? };
        let ability_attack = self.ability_attack(i, e)?;
        let bonus = e.get("_cleave_bonus").and_then(Value::as_i64).unwrap_or(
            close + accuracy - exchange - expertise + delta + self.mod_sum(i, "accuracy")
                + self.mod_sum(i, if e.get("ranged") == Some(&json!(true)) { "accuracy.ranged" } else { "accuracy.melee" })
                + ability_attack - penalty
                - beyond_close as i64 - melee_penalty,
        );
        let punishing = !ranged && !substituted && self.s["units"][i]["mods"].as_array()
            .is_some_and(|m| m.iter().any(|m| m["group"] == json!("punishing")));
        let favored = self.mod_sum(i, "sovereignty") != 0;
        let mut immune_base = self.mod_sum(j, "sovereignty") != 0;
        let natural = truthy(self.sheets[i]["card"].get("natural_limits"));
        let confirm = e.get("confirm").and_then(Value::as_i64).unwrap_or(0) + self.mod_sum(i, "confirm");
        let deceptive = e.get("deceptive").and_then(Value::as_i64).unwrap_or(0);
        if deceptive != 0 && (deceptive % 4 != 0 || deceptive > 0) {
            return reject("deceptive must be a negative multiple of 4, e.g. -4, -8");
        }
        let deceptive_bonus = deceptive.abs() / 4 * 2;
        // abilities.Turn.profile keeps the defender's own immunity apart from
        // its form's: the declared rider re-reads the form after the strike.
        let old_immune = self.nb(j, "critical_immune");
        let crit_immune = old_immune || truthy(form_j.get("critical_immune"));
        let ffg_stunned = self.mod_sum(j, "ffg_stunned") > 0;
        let no_parry = self.mod_sum(j, "frenzied_no_parry") > 0 && self.mod_sum(j, "battle_rage") <= 0;
        let has_dodge = form_j.get("dodge").filter(|v| !v.is_null()).is_some()
            || card.get("dodge").is_some_and(|v| !v.is_null())
            || self.s["units"][j].get("dodge_override").is_some();
        let frenzied_no_defense = no_parry && !has_dodge;
        let all_out = self.nb(j, "all_out") || self.mod_sum(j, "skip") != 0 || ffg_stunned || frenzied_no_defense;
        // resolve_strike sees the form's immunity and a skipped turn's
        // All-Out on the defender itself, restored once it survives.
        let was = [("critical_immune", self.nb(j, "critical_immune"), crit_immune), ("all_out", self.nb(j, "all_out"), all_out)];
        for (field, old, now) in was {
            if old != now {
                self.set_nat(j, field, json!(now));
            }
        }
        let (count, sides, dice_mod) = match parse_dice(e["dice"].as_str().unwrap_or("")) {
            Some(d) => d,
            None => return unsupported("profile dice"),
        };
        let threat = e.get("critical").and_then(Value::as_i64).unwrap_or(20);
        // Owner ruling 2026-12-07: substituted (Insightful) damage confirms
        // and skips the defense, but applies once on a critical.
        let crit_mult = if substituted { 1 } else { e.get("multiplier").and_then(Value::as_i64).unwrap_or(2) };
        let fury = !substituted && e.get("fury") != Some(&json!(false));
        let packets = e.get("nonlethal_packets").and_then(Value::as_array).cloned().unwrap_or_default();
        let (nonlethal_base, nonlethal_fury) = (packets.contains(&json!("base")), packets.contains(&json!("fury")));
        let ignores_armor = e.get("ray_cl").is_some() || e.get("damage_kind").is_some();
        if e.get("damage_kind").is_some() {
            immune_base = false;
        }
        let weapon_bonus = if substituted {
            0
        } else {
            close + e.get("bonus").and_then(Value::as_i64).unwrap_or(0) + self.mod_sum(i, "bonus") + strength_damage
                + extra_damage + cunning
        };
        let to_hit = bonus + deceptive;

        // ---- resolve_strike ----
        let mut x = Map::new();
        x.insert("attacker".into(), json!(self.name(i)));
        x.insert("target".into(), json!(self.name(j)));
        x.insert("label".into(), json!(""));
        let mut raw = self.die(20)?;
        if favored {
            raw = raw.max(self.die(20)?);
        }
        x.insert("initial_d20".into(), json!(raw));
        let roll_would_hit = |r: i64| -> bool {
            let h = r + bonus + deceptive >= ac;
            if natural {
                r == 20 || (r != 1 && h)
            } else {
                h
            }
        };
        let mut would_hit = roll_would_hit(raw);
        let once = self.mod_sum(i, "reroll_miss_per_round") > 0
            && self.s["units"][i].get("miss_reroll_used") != Some(&json!(true));
        // abilities.Turn.rerolls_misses (REROLL_MISSES).
        let every = self.mod_sum(i, "reroll_misses") > 0
            || (self.mod_sum(i, "reroll_misses_faster") > 0
                && self.mod_sum(j, "reroll_misses_faster") <= 0
                && self.sheets[i]["card"]["initiative"].as_i64().unwrap_or(0)
                    >= self.sheets[j]["card"]["initiative"].as_i64().unwrap_or(0));
        if !would_hit && !ranged && (once || every) {
            if once {
                self.s["units"][i]["miss_reroll_used"] = json!(true);
            }
            let reroll = self.die(20)?;
            self.event(json!({"actor": i, "reroll_miss": true, "old_d20": raw, "d20": reroll}));
            raw = reroll;
            would_hit = roll_would_hit(raw);
        }
        self.window.insert("would_hit".into(), json!(would_hit));
        if would_hit {
            self.fire(j, "before", None)?;
        }
        let ac = self.window.get("ac").and_then(Value::as_i64).unwrap_or(ac);
        let roll = self.op(
            "attack_roll",
            json!({"raw": raw, "modifier": to_hit, "ac": ac, "threat_range": threat,
                   "critical_immune": crit_immune, "natural": natural}),
        )?;
        let hit = roll["hit"].as_bool().unwrap_or(false);
        let threatened = roll["threatened"].as_bool().unwrap_or(false);
        let (mut confirmed, mut confirm_raw, mut confirm_total) = (false, Value::Null, Value::Null);
        if threatened && hit {
            let mut c = self.die(20)?;
            if favored {
                c = c.max(self.die(20)?);
            }
            let total = c + to_hit + confirm;
            confirmed = self
                .op("d20_check", json!({"raw": c, "total": total, "target": ac, "natural": natural}))?
                .as_bool()
                .unwrap_or(false);
            confirm_raw = json!(c);
            confirm_total = json!(total);
        }
        for (k, v) in [
            ("to_hit_mod", json!(to_hit)),
            ("d20_raw", json!(raw)),
            ("d20_total", roll["total"].clone()),
            ("target_ac", json!(ac)),
            ("hit_chassis", json!(hit)),
            ("deceptive_spend", json!(deceptive)),
            ("deceptive_bonus_vs_defense", json!(deceptive_bonus)),
            ("targeted", Value::Null),
            ("threatened", json!(threatened)),
            ("confirm_modifier", json!(to_hit + confirm)),
            ("confirm_raw", confirm_raw),
            ("confirm_total", confirm_total),
            ("confirmed_crit", json!(confirmed)),
        ] {
            x.insert(k.into(), v);
        }
        let mut method: Option<&str> = None;
        let mut options = Map::new();
        let mut fury_damage = 0;
        // The DR the strike's damage met (abilities EXTRA_HITS).
        let mut strike_dr = 0;
        'strike: {
            if !hit {
                x.insert("result".into(), json!("MISS (chassis)"));
                x.insert("damage_dealt".into(), json!(0));
                break 'strike;
            }
            // phase_miss: a cancel, phase, then the concealment miss chance
            // (a Blind-Fight reroll in melee).
            // abilities INCORPOREAL: the blow passes through.
            let incorporeal = crate::turn::truthy(&self.sheets[i]["card"]["incorporeal"]) || crate::turn::truthy(&self.sheets[j]["card"]["incorporeal"]);
            let through = if incorporeal { self.passes_through(i, j, e) } else { None };
            let mut phased = false;
            if let Some(why) = through {
                self.event(json!({"actor": i, "target": j, "passes_through": why}));
                phased = true;
            }
            if !phased {
                phased = self.window.get("cancel") == Some(&json!(true));
            }
            if !phased && phase != 0 {
                phased = self.die(100)? <= phase;
            }
            if !phased {
                let mut chance = self.concealment(i, j);
                if chance != 0 {
                    let melee = !truthy(e.get("ranged"));
                    let blind_fight = melee && match self.sheets[i]["card"].get("audit_feats") {
                        Some(Value::Array(l)) => l.contains(&json!("Blind-Fight")),
                        Some(Value::Object(m)) => m.contains_key("Blind-Fight"),
                        Some(Value::String(s)) => s.contains("Blind-Fight"),
                        _ => false,
                    };
                    let training = self.mod_sum(i, "blind_fighting");
                    let half = training >= 2 || (training >= 1 && melee);
                    let reduced = (chance + 1) / 2;
                    let use_half = half && (!blind_fight || chance * chance > reduced * 100);
                    if use_half {
                        chance = reduced;
                    }
                    let mut rolls = vec![self.die(100)?];
                    if rolls[0] <= chance && blind_fight && !use_half {
                        rolls.push(self.die(100)?);
                    }
                    self.event(json!({"actor": i, "concealment": chance, "rolls": rolls}));
                    phased = rolls[rolls.len() - 1] <= chance;
                }
            }
            if phased || self.force_field_miss(i, j, truthy(e.get("ranged")))? {
                x.insert("result".into(), json!("phase"));
                x.insert("damage_dealt".into(), json!(0));
                break 'strike;
            }
            let unconscious = self.unconscious(j);
            let gate = self.op(
                "gate",
                json!({"confirmed": confirmed, "suppressed": self.nb(j, "incapacitated") || unconscious,
                       "all_out": all_out}),
            )?;
            let (mut rolled, mut total, mut rolls, mut target, mut defended) =
                (false, Value::Null, Value::Null, Value::Null, false);
            let note = match gate.as_str() {
                Some("critical") => "Confirmed crit — undefendable, no 3d6 rolled.".to_string(),
                Some("suppressed") if unconscious => "Unconscious from nonlethal damage.".to_string(),
                Some("suppressed") => "Critical suppression through the next affected own turn.".to_string(),
                Some("all_out") if ffg_stunned => format!("{} is Stunned - no active defenses.", self.name(j)),
                Some("all_out") if frenzied_no_defense => format!("{} is Frenzied - no active defenses.", self.name(j)),
                Some("all_out") => format!("{} is All-Out this round — no active defenses.", self.name(j)),
                _ => {
                    // The rating hook: Dodge against the best Parry.
                    let form = self.form(j);
                    let mut dodge = form.get("dodge").filter(|v| !v.is_null()).or(card.get("dodge")).and_then(Value::as_i64);
                    let mut basis = None;
                    if dodge.is_none() {
                        if let Some(o) = self.s["units"][j].get("dodge_override") {
                            dodge = o["value"].as_i64();
                            basis = Some(format!("fixture override: {}", o["label"].as_str().unwrap_or("")));
                        }
                    }
                    let mut primary = if no_parry {
                        None
                    } else {
                        Some(form.get("defense").and_then(Value::as_i64).unwrap_or(self.ni(j, "defense_value")))
                    };
                    let unbalanced = form.get("unbalanced") == Some(&json!(true));
                    if ranged || (unbalanced && self.s["units"][j]["committed"] == json!(true)) {
                        primary = None;
                    }
                    let mut spare = if ranged || no_parry {
                        None
                    } else {
                        form.get("spare_defense").and_then(Value::as_i64).filter(|v| *v != 0)
                    };
                    if self.mod_sum(j, "blinded") > 0 {
                        // abilities BLIND_PENALTY: Parry is a Weapon Skill Test.
                        let cut = if self.mod_sum(j, "blind_fighting") >= 1 { 1 } else { 3 };
                        primary = primary.map(|p| p - cut);
                        spare = spare.map(|p| p - cut);
                    }
                    let prior = self.s["units"][j]["parries"].as_i64().unwrap_or(0);
                    let card_repeat = card.get("repeat").and_then(Value::as_i64).unwrap_or(0);
                    let repeat = form.get("repeat").and_then(Value::as_i64).unwrap_or(card_repeat);
                    let value = match dodge {
                        None => {
                            let best = [(primary, repeat), (spare, card_repeat)]
                                .iter()
                                .filter_map(|(b, k)| b.map(|b| b - prior * k))
                                .max();
                            let Some(best) = best else {
                                return reject(format!("hybrid Dodge unresolved for {}", self.name(j)));
                            };
                            method = Some("Parry");
                            self.s["units"][j]["parries"] = json!(prior + 1);
                            options.insert("dodge".into(), json!("unresolved"));
                            options.insert("parry".into(), json!(best));
                            options.insert("prior_parries".into(), json!(prior));
                            best
                        }
                        Some(d) => {
                            let floor = d + self.mod_sum(j, "dodge");
                            let out = self.op(
                                "select",
                                json!({"dodge": floor, "primary": primary, "spare": spare, "prior": prior,
                                       "repeat": repeat, "spare_repeat": card_repeat}),
                            )?;
                            method = if out[0] == json!("Parry") { Some("Parry") } else { Some("Dodge") };
                            self.s["units"][j]["parries"] = out[3].clone();
                            options.insert("dodge".into(), json!(floor));
                            options.insert("parry".into(), out[1].clone());
                            options.insert("prior_parries".into(), json!(prior));
                            if let Some(b) = &basis {
                                options.insert("dodge_basis".into(), json!(b));
                            }
                            out[2].as_i64().unwrap_or(0)
                        }
                    };
                    let engaged = self.dream(i)["engaged"] == json!(true);
                    let rating = value - 4 * engaged as i64 + self.mod_sum(j, "defense")
                        + 2 * (self.mod_sum(j, "sovereignty") != 0) as i64;
                    let t = self.op(
                        "target",
                        json!({"rating": rating, "penalty": deceptive_bonus, "threats": self.ni(j, "multi_threat_count")}),
                    )?;
                    let faces = [self.die(6)?, self.die(6)?, self.die(6)?];
                    let sum: i64 = faces.iter().sum();
                    let contest = self.op("contest", json!({"target": t, "total": sum, "halve": false, "limits": false}))?;
                    defended = contest[1].as_bool().unwrap_or(false);
                    rolled = true;
                    total = json!(sum);
                    rolls = json!(faces);
                    target = contest[0].clone();
                    format!(
                        "{} {} ({}+{}+{}) vs target {} -> {}",
                        py_str(self.nat(j, "defense_skill")),
                        sum,
                        faces[0],
                        faces[1],
                        faces[2],
                        target,
                        if defended { "DEFENDED" } else { "FAILED" }
                    )
                }
            };
            x.insert("defense_note".into(), json!(note));
            x.insert("defense_rolled".into(), json!(rolled));
            x.insert("defense_total".into(), total);
            x.insert("defense_rolls".into(), rolls);
            x.insert("defense_target".into(), target);
            x.insert("defended".into(), json!(defended));
            if defended {
                x.insert("result".into(), json!("DEFENDED (GURPS contest)"));
                x.insert("damage_dealt".into(), json!(0));
                break 'strike;
            }
            // A ray checks spell resistance after the defense.
            if let Some(cl) = e.get("ray_cl").and_then(Value::as_i64) {
                let sr = self.sr(j).as_i64().unwrap_or(0);
                if sr != 0 {
                    let mut face = self.die(20)?;
                    if favored {
                        face = face.max(self.die(20)?);
                    }
                    let penetration = self.spell_mod(i, e, "spell_penetration");
                    let beat = self.op("d20_check", json!({"raw": face, "total": face + cl + penetration, "target": sr, "natural": false}))?;
                    let failed = beat != json!(true);
                    let ray = truthy(e.get("ranged"));
                    let mut event = json!({"actor": i, "target": j, "ray": ray, "sr": sr, "roll": face, "cl": cl, "resisted": failed});
                    if penetration != 0 {
                        event["penetration"] = json!(penetration);
                    }
                    self.event(event);
                    if failed {
                        x.insert("result".into(), json!("negated after defense"));
                        x.insert("damage_dealt".into(), json!(0));
                        break 'strike;
                    }
                }
            }
            // ---- damage, with the damage hook ----
            let mut dmg_rolls = Vec::new();
            for _ in 0..count {
                dmg_rolls.push(self.die(sides)?);
            }
            let mut dmg_total = dmg_rolls.iter().sum::<i64>() + dice_mod + weapon_bonus;
            let scale = match e.get("scale") {
                None => 1,
                Some(v) if is_int(v) => v.as_i64().unwrap_or(1),
                Some(_) => return unsupported("profile scale"),
            };
            let mut precision = 0;
            // SRD sneak attack: with precision_when, precision only against a
            // target denied its Dexterity bonus to AC or flanked by i.
            // Flanking is a melee condition (SRD Combat), so a ranged strike
            // counts only the denial.
            let sneak = e.get("precision").filter(|p| truthy(Some(p)) && !crit_immune).filter(|_| {
                e.get("precision_when") != Some(&json!(PRECISION_WHEN)) || dex_denied
                    || (!ranged && self.flanks(i, j))
            });
            if substituted {
                // Insightful Strike: d20 + Concentration, with its modifiers.
                let check = e["check_bonus"].as_i64().unwrap_or(0) + self.skill_mod(i, "concentration");
                dmg_total = (dmg_rolls.iter().sum::<i64>() + check) * scale;
            } else {
                // abilities.Turn.profile drop_lowest (40K Tearing, WFRP Impact):
                // extra dice of the same size, then the lowest removed that
                // many times, earliest first on a tie.
                if let Some(k) = e.get("drop_lowest").and_then(Value::as_i64).filter(|k| *k > 0) {
                    let before: i64 = dmg_rolls.iter().sum();
                    for _ in 0..k {
                        dmg_rolls.push(self.die(sides)?);
                    }
                    let mut dropped = Vec::new();
                    for _ in 0..k {
                        let low = *dmg_rolls.iter().min().unwrap_or(&0);
                        let at = dmg_rolls.iter().position(|r| *r == low).unwrap_or(0);
                        dropped.push(dmg_rolls.remove(at));
                    }
                    dmg_total += dmg_rolls.iter().sum::<i64>() - before;
                    x.insert("dropped_dice".into(), json!(dropped));
                }
                if let Some(p) = e.get("proven").and_then(Value::as_i64).filter(|p| *p > 0) {
                    let before: i64 = dmg_rolls.iter().sum();
                    for r in &mut dmg_rolls {
                        if *r < p {
                            *r = p;
                        }
                    }
                    dmg_total += dmg_rolls.iter().sum::<i64>() - before;
                }
                // abilities die_cap (40K Primitive (X)): each die above X counts as X.
                if let Some(p) = e.get("die_cap").and_then(Value::as_i64).filter(|p| *p > 0) {
                    let before: i64 = dmg_rolls.iter().sum();
                    for r in &mut dmg_rolls {
                        *r = (*r).min(p);
                    }
                    dmg_total += dmg_rolls.iter().sum::<i64>() - before;
                }
                if let Some(p) = sneak {
                    precision = self.roll_value(p)?;
                }
                if e.get("best_pair") == Some(&json!(true)) {
                    let mut faces = Vec::new();
                    for _ in 0..count {
                        faces.push(self.die(sides)?);
                    }
                    let alt = faces.iter().sum::<i64>() + dice_mod
                        + e.get("bonus").and_then(Value::as_i64).unwrap_or(0) + self.mod_sum(i, "bonus") + strength_damage
                        + extra_damage + cunning;
                    let extra = match sneak {
                        Some(p) => self.roll_value(p)?,
                        None => 0,
                    };
                    self.event(json!({"actor": i, "damage_pairs": [[dmg_total, precision], [alt, extra]]}));
                    if alt + extra > dmg_total + precision {
                        dmg_total = alt;
                        dmg_rolls = faces;
                        precision = extra;
                    }
                }
                dmg_total *= scale;
            }
            if ambush {
                let bonus = ((roll["total"].as_i64().unwrap_or(0) - ac - 2) / 4).clamp(0, 4);
                if bonus > 0 {
                    x.insert("ambush_damage".into(), json!(bonus));
                    dmg_total += bonus;
                }
            }
            // abilities.Turn.profile location_armour: the target's Armour
            // Points at the hit (a d100 location when they differ by
            // location), after Primitive and Penetration, replace the body's
            // points in this strike's DR.
            // abilities DR_BYPASS: entries the strike's properties overcome
            // drop out; a GURPS armor divisor divides what is left.
            let props = strike_properties(e, &self.s["units"][i]["mods"]);
            let (standing, overcome) = self.dr_parts(j, &props)?;
            let divisor = e.get("armor_divisor");
            let mut dr = if ignores_armor { standing } else { divide_dr(standing, divisor) };
            if !ignores_armor {
                if let Some(armour) = self.sheets[j]["card"].get("armour").cloned() {
                    let points = armour["points"].clone();
                    let face = if points.is_object() { Some(self.die(100)?) } else { None };
                    let primitive_armour = armour.get("primitive") == Some(&json!(true));
                    let pen = if !primitive_armour && e.get("primitive_pen_only") == Some(&json!(true)) {
                        0
                    } else {
                        e.get("pen").and_then(Value::as_i64).unwrap_or(0)
                    };
                    let hit = self.op(
                        "location_armour",
                        json!({"points": points, "table": armour.get("table").cloned().unwrap_or(Value::Null),
                               "roll": face, "pen": pen,
                               "primitive_weapon": e.get("primitive") == Some(&json!(true)),
                               "primitive_armour": primitive_armour}),
                    )?;
                    let mut ap = hit["points"].as_i64().unwrap_or(0);
                    // abilities 40K CRITICAL DAMAGE: armour a Critical Effect destroyed.
                    let loss = self.mod_sum(j, &format!("ap_loss.{}", hit["location"].as_str().unwrap_or("body")));
                    if loss != 0 {
                        ap = (ap - loss).max(0);
                    }
                    // abilities WARP_WEAPON: physical armour unless warp-warded.
                    let warp = e.get("ignore_armour") == Some(&json!("mundane")) && armour["warp_warded"] != json!(true);
                    if warp {
                        ap = 0;
                    }
                    let mut remaining = (standing - hit["reference"].as_i64().unwrap_or(0) + ap).max(0);
                    // abilities Daemonic: force/holy/sanctified weapons and a
                    // Daemonic attacker ignore the added Toughness Bonus.
                    let mut bypass = 0;
                    if let Some(bonus) = self.sheets[j]["card"]["daemonic_toughness"]["bonus"].as_i64() {
                        if truthy(e.get("daemonic_bane"))
                            || self.sheets[i]["card"].get("daemonic_toughness").is_some()
                        {
                            bypass = bonus.min(remaining);
                            remaining -= bypass;
                        }
                    }
                    dr = divide_dr(remaining, divisor);
                    let mut record = json!({"points": ap, "dr": dr});
                    if warp {
                        record["armour_bypassed"] = json!(true);
                    }
                    if let Some(face) = face {
                        record["location"] = hit["location"].clone();
                        record["location_d100"] = json!(face);
                    }
                    if bypass != 0 {
                        record["daemonic_toughness_bypassed"] = json!(bypass);
                    }
                    x.insert("armour".into(), record);
                }
            }
            strike_dr = dr;
            let (multiplier, source) = if confirmed {
                (crit_mult, json!(format!("confirmed crit x{crit_mult}")))
            } else {
                (1, Value::Null)
            };
            let armor = self.op(
                "armor_damage",
                json!({"raw": dmg_total, "dr": dr, "ignores_armor": ignores_armor, "multiplier": multiplier}),
            )?;
            let mut packet = if immune_base { 0 } else { armor["final"].as_i64().unwrap_or(0) };
            // abilities ALIGNED_DICE through fused_round extra_weapon_damage:
            // the dice join the weapon damage and take the DR the base left.
            let mut aligned_rolls = Vec::new();
            let mut extra = 0;
            for d in aligned_entries(e, &self.s["units"][i]["mods"]) {
                if target_matches(&card, &json!({"alignments": d["alignments"].clone()})) {
                    let raw = self.roll_value(&d["value"])?;
                    aligned_rolls.push(json!({"alignments": d["alignments"].clone(), "value": d["value"].clone(), "raw": raw}));
                    extra += raw;
                }
            }
            // abilities EXTRA_DICE: untyped dice after the aligned ones;
            // "within" only while the foes stand that close (Melta).
            let gap = self.distance(i);
            let extras: Vec<Value> = e
                .get("extra_dice")
                .and_then(Value::as_array)
                .into_iter()
                .flatten()
                .filter(|x| x.get("living") != Some(&json!(true)) || living(&card))
                .filter(|x| x.get("within").and_then(Value::as_i64).is_none_or(|w| gap <= w as f64))
                .cloned()
                .collect();
            let mut extra_rolls = Vec::new();
            for d in &extras {
                let mut value = d["value"].as_str().unwrap_or("").to_string();
                if d.get("per_multiplier") == Some(&json!(true)) {
                    if !confirmed {
                        continue;
                    }
                    let multiplier = e.get("multiplier").and_then(Value::as_i64).unwrap_or(2);
                    let Some((n, sides)) = value.split_once('d') else { return unsupported("extra dice") };
                    let Ok(n) = n.parse::<i64>() else { return unsupported("extra dice") };
                    value = format!("{}d{}", n * (multiplier - 1), sides);
                }
                let raw = self.roll(&value)?;
                let mut rolled = Map::new();
                for k in EXTRA_FLAGS {
                    if d.get(*k) == Some(&json!(true)) {
                        rolled.insert((*k).into(), json!(true));
                    }
                }
                rolled.insert("value".into(), json!(value));
                rolled.insert("raw".into(), json!(raw));
                extra_rolls.push(Value::Object(rolled));
                extra += raw;
            }
            let mut extra_applied = 0;
            if !aligned_rolls.is_empty() || !extras.is_empty() {
                let left = (dr - armor["dr_applied"].as_i64().unwrap_or(0)).max(0);
                let extra_dr = if ignores_armor { 0 } else { extra.min(left) };
                let applied = if immune_base { 0 } else { extra - extra_dr };
                x.insert("extra_weapon_damage".into(), json!({"raw": extra, "applied": applied}));
                packet += applied;
                extra_applied = applied;
            }
            if let Some(kind) = e.get("damage_kind").and_then(Value::as_str) {
                let resistance = if self.mod_sum(j, "sovereignty") != 0 && kind != "force" {
                    json!("immune")
                } else {
                    self.resistance(j, kind)
                };
                let applied = self.typed(j, kind, packet, &resistance)?;
                x.insert("base_packet".into(), json!({"kind": kind, "raw": packet, "applied": applied}));
                packet = applied;
            } else if e.get("cutting_wound") == Some(&json!(true)) {
                let injury = packet + packet / 2;
                x.insert("base_packet".into(), json!({"kind": "cutting", "raw": packet, "applied": injury}));
                packet = injury;
            }
            let base_nonlethal = if nonlethal_base { packet } else { 0 };
            // The riders hook.
            let dreaming = self.dream(i);
            let has_riders = !substituted
                && (punishing || truthy(e.get("riders")) || e.get("_boon_rider").is_some()
                    || truthy(e.get("crit_riders")) || truthy(e.get("precision")) || favored
                    || dreaming["precision"] == json!(true));
            if has_riders {
                let mut parts: Vec<Value> = e.get("riders").and_then(Value::as_array).cloned().unwrap_or_default();
                if let Some(boon) = e.get("_boon_rider") {
                    parts.push(boon.clone());
                }
                if punishing {
                    parts.push(json!({"kind": "physical", "value": "1d6"}));
                }
                if precision != 0 {
                    parts.push(json!({"kind": "precision", "value": precision}));
                }
                if dreaming["engaged"] == json!(true) && dreaming["precision"] == json!(true) && i == self.i
                    && e.get("ranged") != Some(&json!(true)) && !crit_immune
                {
                    parts.push(json!({"kind": "precision", "value": "4d6"}));
                    self.set_dream(i, "precision", json!(false));
                }
                if favored && e.get("primary") == Some(&json!(true)) {
                    parts.push(json!({"kind": "negative", "value": "4d6"}));
                }
                // abilities.crit_rider_parts (CRIT_RIDERS): on a confirmed
                // critical only, after every other rider.
                if confirmed {
                    let multiplier = e.get("multiplier").and_then(Value::as_i64).unwrap_or(2);
                    for r in e.get("crit_riders").and_then(Value::as_array).cloned().unwrap_or_default() {
                        let mut value = r["value"].clone();
                        if r.get("per_multiplier") == Some(&json!(true)) {
                            let text = value.as_str().unwrap_or("");
                            let Some((n, sides)) = text.split_once('d') else {
                                return unsupported("per-multiplier critical rider dice");
                            };
                            let Ok(n) = n.parse::<i64>() else {
                                return unsupported("per-multiplier critical rider dice");
                            };
                            value = json!(format!("{}d{}", n * (multiplier - 1), sides));
                        }
                        parts.push(json!({"kind": r["kind"].clone(), "value": value, "critical": true}));
                    }
                }
                let first = e.get("riders").and_then(Value::as_array).map_or(0, Vec::len);
                let mut list = Vec::new();
                for (n, part) in parts.iter().enumerate() {
                    let kind = part["kind"].as_str().unwrap_or("").to_string();
                    let rolled = self.roll_value(&part["value"])?;
                    let raw = 0.max(rolled - (beyond_close && n == 0 && first > 0) as i64);
                    let mut resistance = self.resistance(j, &kind);
                    if part.get("mind_affecting") == Some(&json!(true)) {
                        let card = &self.sheets[j]["card"];
                        if card.get("effect_immunities").and_then(Value::as_array)
                            .is_some_and(|tags| tags.contains(&json!("mind_affecting")))
                            || matches!(card["type"]["type"].as_str(), Some("undead" | "construct" | "ooze" | "plant" | "vermin"))
                        {
                            resistance = json!("immune");
                        }
                    }
                    if kind == "electricity" && resistance == json!("immune") && e.get("bypass_electric") == Some(&json!(true)) {
                        resistance = json!(0);
                    }
                    if self.mod_sum(j, "sovereignty") != 0 && !matches!(kind.as_str(), "radiant" | "force" | "divine") {
                        resistance = json!("immune");
                    }
                    let applied = self.typed(j, &kind, raw, &resistance)?;
                    let mut rider = json!({"kind": kind, "raw": raw, "applied": applied});
                    if part.get("critical") == Some(&json!(true)) {
                        rider["critical"] = json!(true);
                    }
                    list.push(rider);
                    packet += applied;
                }
                x.insert("riders".into(), json!(list));
            }
            let mut lethal = packet - base_nonlethal;
            if lethal != 0 {
                lethal = self.absorb(j, lethal);
            }
            let after = self.op(
                "injury_packet",
                json!({"hp": self.ni(j, "hp"), "nonlethal": self.nat(j, "nonlethal"),
                       "lethal_damage": lethal, "nonlethal_damage": base_nonlethal}),
            )?;
            self.set_nat(j, "hp", after[0].clone());
            self.set_nat(j, "nonlethal", after[1].clone());
            if nonlethal_base {
                x.insert("nonlethal_damage".into(), json!(base_nonlethal));
            }
            let hp = self.ni(j, "hp");
            for (k, v) in [
                ("dmg_rolls", json!(dmg_rolls)),
                ("dmg_mod", json!(dice_mod)),
                ("mighty_blow_applied", json!(false)),
                ("raw_damage_before_dr", json!(dmg_total)),
                ("dr_applied", armor["dr_applied"].clone()),
                ("damage_after_dr", armor["after_dr"].clone()),
                ("multiplier", json!(multiplier)),
                ("multiplier_source", source),
                ("damage_dealt", json!(packet)),
                ("target_hp_after", json!(hp)),
            ] {
                x.insert(k.into(), v);
            }
            if !overcome.is_empty() {
                x.insert("dr_overcome".into(), json!(overcome));
            }
            if let Some(d) = divisor {
                x.insert("armor_divisor".into(), d.clone());
            }
            if !aligned_rolls.is_empty() {
                x.insert("aligned_dice".into(), json!(aligned_rolls));
            }
            if !extra_rolls.is_empty() {
                let drained: i64 = extra_rolls
                    .iter()
                    .filter(|r| r.get("drain") == Some(&json!(true)))
                    .map(|r| r["raw"].as_i64().unwrap_or(0))
                    .sum();
                x.insert("extra_dice".into(), json!(extra_rolls));
                let healed = drained.min(extra_applied);
                if healed != 0 {
                    let out = self.op(
                        "heal",
                        json!({"hp": self.ni(i, "hp"), "max_hp": self.ni(i, "max_hp"), "value": healed, "pool": Value::Null}),
                    )?;
                    self.set_nat(i, "hp", out[0].clone());
                    x.insert("drained".into(), json!(healed));
                }
            }
            if (confirmed || hp <= 0) && !crit_immune && !(immune_base && packet == 0) {
                let table = self.critical_table(j, packet, None)?;
                x.insert("crit_table".into(), table);
            }
            if fury && !immune_base && !dmg_rolls.is_empty() && dmg_rolls.iter().all(|&r| r == sides) {
                let bonus_roll = self.die(sides)?;
                let left = if nonlethal_fury {
                    let after = self.op(
                        "injury_packet",
                        json!({"hp": self.ni(j, "hp"), "nonlethal": self.nat(j, "nonlethal"),
                               "lethal_damage": 0, "nonlethal_damage": bonus_roll}),
                    )?;
                    self.set_nat(j, "nonlethal", after[1].clone());
                    let before = x.get("nonlethal_damage").and_then(Value::as_i64).unwrap_or(0);
                    x.insert("nonlethal_damage".into(), json!(before + bonus_roll));
                    after[0].clone()
                } else {
                    let taken = self.absorb(j, bonus_roll);
                    self.op("damage", json!({"hp": self.ni(j, "hp"), "amount": taken}))?
                };
                self.set_nat(j, "hp", left.clone());
                fury_damage = bonus_roll;
                x.insert(
                    "fury".into(),
                    json!({"trigger_rule": "all base dice maxed", "bonus_roll": bonus_roll,
                           "bonus_damage": bonus_roll, "target_hp_after_fury": left}),
                );
            }
            x.insert("result".into(), json!("HIT — damage dealt"));
        }
        // Back in profile.
        if cunning != 0 {
            x.insert("battle_cunning".into(), json!(cunning));
        }
        if let Some(sha) = mobility {
            x.insert("mobility".into(), json!({"bonus": 4, "source": sha}));
        }
        if into_melee {
            x.insert("firing_into_melee".into(), json!({"penalty": -melee_penalty, "precise_shot": precise}));
        }
        if self.s["units"][j].get("dodge_target") == Some(&json!(i)) && !loses_dodge {
            x.insert("designated_dodge".into(), json!(1));
        }
        if exchange != 0 {
            x.insert(
                "power_attack".into(),
                json!({"penalty": exchange, "damage_bonus": extra_damage, "category": e["power_category"]}),
            );
        }
        if let (Some(m), true) = (method, x.get("defense_rolled") == Some(&json!(true))) {
            if m == "Parry" {
                self.saw_parry = true;
            }
            if self.trace {
                x.insert("defense_options".into(), Value::Object(options));
            }
            x.insert("active_defense".into(), json!(m));
            let note = x["defense_note"].as_str().unwrap_or("").to_string();
            let rest = note.split_once(' ').map_or("", |(_, r)| r);
            x.insert("defense_note".into(), json!(format!("{m} {rest}")));
        }
        if e.get("flurry_slots").and_then(Value::as_array).is_some_and(|f| f.contains(&json!(slot))) {
            x.insert("flurry".into(), json!(true));
        }
        let boon_hit = if x.contains_key("dmg_rolls") { e["_boon_rider"]["hit_effect"].as_str() } else { None };
        if boon_hit == Some("max_hp_loss") {
            let damage = x["damage_dealt"].as_i64().unwrap_or(0) + fury_damage;
            self.necrotic_boon_maximum(j, damage, &mut x);
        }
        if let Some(blow) = e.get("killing_blow").filter(|b| crate::turn::truthy(b)) {
            // abilities KILLING_BLOW: a confirmed natural 20 that deals damage slays.
            let spared = blow != &json!("heroic")
                && self.sheets[j]["card"].get("effect_immunities").and_then(Value::as_array)
                    .is_some_and(|tags| tags.contains(&json!("killing_blow")));
            if !ranged
                && x.get("d20_raw") == Some(&json!(20))
                && x.get("confirmed_crit") == Some(&json!(true))
                && x.get("damage_dealt").and_then(Value::as_i64).unwrap_or(0) > 0
                && self.ni(j, "hp") > 0
                && !spared
            {
                self.set_nat(j, "hp", json!(0));
                x.insert("killing_blow".into(), json!(true));
                x.insert("target_hp_after".into(), json!(0));
            }
        }
        if self.last_blow {
            x.insert("deathblow".into(), json!(true));
        }
        if e.get("extra_hits").is_some_and(crate::turn::truthy) && x.get("result") == Some(&json!("HIT — damage dealt")) {
            self.extra_hits(j, e, &mut x, weapon_bonus, strike_dr, sides, None)?;
        } else if e.get("extra_hits").is_some_and(crate::turn::truthy)
            && e["extra_hits"]["per"].as_i64().unwrap_or(0) != 0
            && x.get("defended") == Some(&json!(true))
            && x.get("active_defense") == Some(&json!("Dodge"))
        {
            // abilities DODGE_BURST.
            let props = strike_properties(e, &self.s["units"][i]["mods"]);
            let (standing, _) = self.dr_parts(j, &props)?;
            let dr = divide_dr(standing, e.get("armor_divisor"));
            let degrees = x["defense_target"].as_i64().unwrap_or(0) - x["defense_total"].as_i64().unwrap_or(0);
            self.extra_hits(j, e, &mut x, weapon_bonus, dr, sides, Some(degrees))?;
        }
        let hp_lost = hp_before - self.ni(j, "hp");
        self.survive(j)?;
        for (field, old, now) in was {
            if old != now {
                self.set_nat(j, field, json!(old));
            }
        }
        let reply = self.window.get("reply").cloned().filter(|r| !r.is_null());
        self.window = old_window;
        self.event(Value::Object(x.clone()));
        let hp_now = self.ni(j, "hp");
        if hp_now < hp_before && hp_now > 0 && self.sheets[j]["card"].get("critical_damage").is_some() {
            // abilities 40K CRITICAL DAMAGE.
            let kind = e.get("damage_type").and_then(Value::as_str).unwrap_or("impact").to_string();
            let location = x.get("armour").and_then(|a| a.get("location")).and_then(Value::as_str).map(String::from);
            self.forty_k_critical(i, j, &kind, location.as_deref(), nightmare_bane(e))?;
            self.survive(j)?;
        }
        if x.get("defense_rolled") == Some(&json!(true)) {
            if let Some(c) = self.s["units"][j].get_mut("casting") {
                c["distracted"] = json!(true);
            }
        }
        self.struck(i, j, &x, e);
        if x.get("defended") == Some(&json!(true)) && x.get("active_defense") == Some(&json!("Parry"))
            && self.sheets[j]["card"]["power_field_parry"] == json!(true)
        {
            self.power_field(j, i, e)?;
        }
        let displaced = boon_hit == Some("push_5") && self.thunder_boon_contact(i, j, e)?;
        if self.adaptive[j] {
            let incoming = self.s["units"][j].get("incoming").and_then(Value::as_i64).unwrap_or(0);
            self.s["units"][j]["incoming"] = json!(incoming + 1);
        }
        if let Some(limb) = self.form(j).get("limb").cloned() {
            if self.crippled(j, &limb) {
                self.lost(j, "impaired")?;
            }
        }
        let hit_through = x.get("hit_chassis") == Some(&json!(true))
            && x.get("defended") != Some(&json!(true))
            && !matches!(x.get("result").and_then(Value::as_str), Some("phase" | "negated after defense"));
        if hit_through {
            for sub in e.get("contact").and_then(Value::as_array).cloned().unwrap_or_default() {
                if sub["op"] == "frighten" || !self.done() {
                    self.effect(i, &sub)?;
                }
            }
        }
        let dealt = x["damage_dealt"].as_i64().unwrap_or(0);
        let dealt_total = dealt + fury_damage;
        let damaging = dealt_total > 0;
        if hit_through && !self.done() {
            if let Some(rating) = e.get("snare").and_then(Value::as_i64) {
                self.snare(i, j, rating)?;
            }
            if let Some(stun) = e.get("stun_test") {
                let on_damage = stun.get("on_damage").and_then(Value::as_bool).unwrap_or(false);
                if !on_damage || damaging {
                    self.ffg_stun(i, j, stun, dealt_total, nightmare_bane(e))?;
                }
            }
            if let Some(toxic) = e.get("toxic") {
                let on_hit = truthy(toxic.get("on_hit"));
                if damaging || on_hit {
                    // abilities TOXIC: one test for each hit that dealt
                    // damage (the Toxic trait: for each hit).
                    let extra: Vec<i64> = x.get("extra_hits").and_then(Value::as_array).into_iter().flatten()
                        .map(|h| h["damage"].as_i64().unwrap_or(0)).collect();
                    let mut hits = vec![dealt_total - extra.iter().sum::<i64>()];
                    hits.extend(extra);
                    for dealt in hits {
                        if (dealt > 0 || on_hit) && !self.done() {
                            self.toxic(i, j, toxic, dealt)?;
                        }
                    }
                }
            }
            if self.sheets[j]["card"]["toxic_retaliation"].is_object() && damaging {
                // abilities TOXIC_RETALIATION: each hit that dealt Damage.
                let extra: Vec<i64> = x.get("extra_hits").and_then(Value::as_array).into_iter().flatten()
                    .map(|h| h["damage"].as_i64().unwrap_or(0)).collect();
                let mut hits = vec![dealt_total - extra.iter().sum::<i64>()];
                hits.extend(extra);
                let kind = e.get("damage_type").and_then(Value::as_str).unwrap_or("impact").to_string();
                for dealt in hits {
                    if dealt > 0 && !self.done() {
                        self.toxic_retaliation(i, j, &kind)?;
                    }
                }
            }
        }
        let set_reason = |t: &mut Turn, reason: Value| {
            if let Some(k) = declared {
                t.events[k]["no_trigger_reason"] = reason;
            }
        };
        if declared.is_some() && !damaging {
            let reason = if x.get("defended") == Some(&json!(true)) {
                x.get("active_defense").cloned().unwrap_or(json!("active defense"))
            } else if x.get("result") == Some(&json!("HIT — damage dealt")) {
                json!("zero damage")
            } else {
                x.get("result").cloned().unwrap_or(json!("zero damage"))
            };
            set_reason(self, reason);
        }
        if damaging {
            let score = self.s["score"][i].as_i64().unwrap_or(0);
            self.s["score"][i] = json!(score + 1);
            // abilities DRAIN_TEMP_HP: the damage this strike dealt, to hit
            // points and to the target's temporary hit points.
            if let Some(drain) = e.get("drain_temp_hp") {
                let dealt = hp_lost + self.soaked[j] - soaked_before;
                let gained = match drain.get("over").and_then(Value::as_i64) {
                    Some(over) => dealt.min(hp_before + pool_before + over),
                    None => dealt,
                };
                if gained > 0 {
                    let pool = json!({"op": "mod", "stat": "temp_hp", "value": gained, "group": drain["group"],
                                      "until": "end", "turns": drain["turns"]});
                    self.effect(i, &pool)?;
                }
            }
            if self.ni(j, "hp") <= 0
                && !ranged
                && self.sheets[j]["card"].get("deathblow").is_some()
                && self.s["units"][j].get("deathblow_used") != Some(&json!(true))
            {
                self.deathblow(j)?;
            }
            if self.ni(j, "hp") <= 0 && !self.done() && self.after_drop(i, j, e, bonus, exchange, opportunity)? {
                set_reason(self, json!("target dropped before save"));
                return Ok(false);
            }
            if self.done() {
                set_reason(self, json!("encounter ended before save"));
                return Ok(false);
            }
            if let (Some(k), Some(d)) = (declared, &declaration) {
                let immune = d.get("immunity") == Some(&json!("stun"))
                    && (old_immune
                        || truthy(self.form(j).get("critical_immune"))
                        || self.sheets[j]["card"].get("effect_immunities").and_then(Value::as_array)
                            .is_some_and(|l| l.contains(&json!("stun"))));
                let saved = if immune {
                    false
                } else {
                    self.save(j, d["save"].as_str().unwrap_or(""), d["dc"].as_i64().unwrap_or(0), &[])?
                };
                self.events[k]["result"] = json!(if immune { "immune" } else if saved { "saved" } else { "applied" });
                if immune && self.adaptive[i] {
                    let unit = self.s["units"][i].as_object_mut().expect("validated unit");
                    let list = unit.entry("observed_immunity").or_insert_with(|| json!([]));
                    if let Some(l) = list.as_array_mut() {
                        l.push(json!([j, d["name"]]));
                    }
                }
                if !immune && !saved {
                    // Owner ruling 2026-12-07: a stun lasts through the
                    // target's next turn, so one applied during the target's
                    // own turn gains a turn; "current" is the comparison.
                    let extend = self.s.get("stun_duration").and_then(Value::as_str).unwrap_or("next_target_end")
                        == "next_target_end"
                        && j == self.i
                        && d.get("immunity") == Some(&json!("stun"));
                    for mut sub in d["effects"].as_array().cloned().unwrap_or_default() {
                        if extend
                            && sub.get("op") == Some(&json!("mod"))
                            && sub.get("target") == Some(&json!("other"))
                            && sub.get("until") == Some(&json!("end"))
                        {
                            let n = sub.get("turns").and_then(Value::as_i64).unwrap_or(1);
                            sub["turns"] = json!(n + 1);
                        }
                        self.effect(i, &sub)?;
                    }
                }
            }
            if !*applied || !truthy(e.get("once")) {
                for sub in e.get("on_hit").and_then(Value::as_array).cloned().unwrap_or_default() {
                    if !self.done() {
                        self.effect(i, &sub)?;
                    }
                }
                *applied = true;
            }
            let old = std::mem::replace(&mut self.window, Map::new());
            self.window.insert("melee_contact".into(), json!(!ranged));
            self.fire(j, "hurt", None)?;
            self.window = old;
        } else if x.get("hit_chassis") != Some(&json!(true)) {
            let old = std::mem::replace(&mut self.window, Map::new());
            self.window.insert("melee_contact".into(), json!(!ranged));
            self.fire(j, "miss", None)?;
            self.window = old;
            if let Some(reply) = reply {
                if !self.disabled(j) && !self.done() {
                    match self.power_blocker(j, std::slice::from_ref(&reply)) {
                        Some(blocker) => self.event(json!({"actor": j, "target": i, "riposte_skipped": blocker})),
                        None => self.profile(j, &reply, false)?,
                    }
                }
            }
        } else if x.get("defended") == Some(&json!(true)) && x.get("active_defense") == Some(&json!("Parry")) {
            // abilities PARRIED (40K Counter Attack, owner ruling 2026-12-19
            // (a)): the defender's window after it Parried the blow.
            let old = std::mem::replace(&mut self.window, Map::new());
            self.window.insert("melee_contact".into(), json!(!ranged));
            self.fire(j, "parried", None)?;
            self.window = old;
        }
        if x.get("hit_chassis") == Some(&json!(true)) && x.get("defended") != Some(&json!(true)) && !ranged
            && !self.done() && !self.disabled(i)
        {
            // abilities FOLLOW_UP (40K Furious Assault, owner ruling
            // 2026-12-19 (a)): the attacker's window after a melee hit that
            // was not Dodged or Parried, damaging or not.
            let old = std::mem::replace(&mut self.window, Map::new());
            self.window.insert("melee_contact".into(), json!(true));
            self.fire(i, "hit", None)?;
            self.window = old;
        }
        Ok(!displaced)
    }

    /// Penetration applies to the target's Armour Points, separately from other DR.
    fn focus_hit_soak(&mut self, i: usize, j: usize, value: i64, effect: &Value) -> R<i64> {
        let hit = &effect["ffg_hit"];
        let standing = self.dr(j)?;
        let mut pen = hit["pen"].as_i64().expect("validated Focus penetration");
        if hit["fatigue_pen"] == json!(true) {
            pen += self.s["units"][j]["fatigue"].as_i64().unwrap_or(0);
        }
        let mut event = json!({"actor": i, "target": j, "focus_hit": value, "pen": pen, "kind": effect["kind"]});
        let (mut ap, mut reference) = (0, 0);
        let location = hit["location"].as_str().unwrap_or("rolled");
        if location == "head" {
            event["location"] = json!("head");
        }
        if let Some(armour) = self.sheets[j]["card"].get("armour").cloned() {
            let mut points = armour["points"].clone();
            let mode = hit["ignore_armour"].as_str();
            let mut face = None;
            let lookup = if points.is_object() {
                match location {
                    "body" => { points = points["body"].clone(); None }
                    "head" => Some(1),
                    _ if mode == Some("all") => { points = points["body"].clone(); None }
                    _ => { face = Some(self.die(100)?); face }
                }
            } else { None };
            let result = self.op("location_armour", json!({
                "points": points, "table": armour["table"], "roll": lookup, "pen": pen,
                "primitive_weapon": false, "primitive_armour": armour["primitive"] == json!(true),
            }))?;
            ap = result["points"].as_i64().unwrap_or(0);
            reference = result["reference"].as_i64().unwrap_or(0);
            if mode == Some("all") || (mode == Some("mundane") && armour["warp_warded"] != json!(true)) {
                event["armour_bypassed"] = json!(true);
                ap = 0;
            }
            // abilities 40K CRITICAL DAMAGE: armour a Critical Effect destroyed.
            let loss = self.mod_sum(j, &format!("ap_loss.{}", result["location"].as_str().unwrap_or("body")));
            if loss != 0 {
                ap = (ap - loss).max(0);
            }
            event["points"] = json!(ap);
            if let Some(face) = face {
                event["location"] = result["location"].clone();
                event["location_d100"] = json!(face);
            } else if location == "body" {
                event["location"] = json!("body");
            }
        } else if standing > 0 {
            event["armour_unresolved"] = json!(true);
        } else {
            event["points"] = json!(0);
        }
        self.hit_location = event["location"].as_str().map(String::from);
        let mut other = (standing - reference).max(0);
        if hit["psychic"] == json!(true) {
            if let Some(bonus) = self.sheets[j]["card"]["daemonic_toughness"]["bonus"].as_i64() {
                let bypass = bonus.min(other);
                other -= bypass;
                event["daemonic_toughness_bypassed"] = json!(bypass);
            }
        }
        if let Some(felling) = hit["felling"].as_i64() {
            event["felling"] = json!(felling);
            if let Some(bonus) = self.sheets[j]["card"]["unnatural_toughness"]["bonus"].as_i64() {
                let reduction = felling.min(bonus).min(other);
                other -= reduction;
                event["unnatural_toughness_reduced"] = json!(reduction);
            } else {
                event["felling_unresolved"] = json!(true);
            }
        }
        let dr = other + ap;
        event["dr"] = json!(dr);
        self.event(event);
        Ok(dr)
    }

    /// abilities.roll for a value that may be an int or a dice expression.
    fn roll_value(&mut self, v: &Value) -> R<i64> {
        match v {
            Value::String(x) => self.roll(x),
            v if is_int(v) => Ok(v.as_i64().unwrap_or(0)),
            _ => unsupported("value other than an int or dice"),
        }
    }

    /// fused_round.typed_damage: flat reduction before halving. Immunity blocks the packet.
    fn typed(&mut self, j: usize, kind: &str, raw: i64, resistance: &Value) -> R<i64> {
        let mut applied = self.typed_damage(raw, resistance)?;
        // abilities.Turn.typed: VULNERABLE doubles, REGENERATION_BYPASS notes the kind.
        let listed = |card: &Value, key: &str| {
            card.get(key).and_then(Value::as_array).is_some_and(|l| l.iter().any(|k| k.as_str() == Some(kind)))
        };
        if listed(&self.sheets[j]["card"], "vulnerable") {
            applied *= 2;
        }
        if applied > 0 && listed(&self.sheets[j]["card"], "regeneration_bypass") {
            let u = &mut self.s["units"][j];
            if u.get("hurt_kinds").is_none() {
                u["hurt_kinds"] = json!([]);
            }
            if let Some(kinds) = u["hurt_kinds"].as_array_mut() {
                if !kinds.iter().any(|k| k.as_str() == Some(kind)) {
                    kinds.push(json!(kind));
                }
            }
        }
        Ok(applied)
    }

    fn typed_damage(&mut self, raw: i64, resistance: &Value) -> R<i64> {
        let immune = resistance == &json!("immune");
        let half = resistance["half"] == json!(true);
        let r = if half { resistance["flat"].as_i64().unwrap_or(0) } else { resistance.as_i64().unwrap_or(0) };
        let applied = if raw < 0 || r < 0 {
            // The transition refuses a negative packet; the reference's own
            // fused_round.typed_damage does not (a 1d4-3 ray that rolls -2
            // lands 0): `0 if immune else max(0, raw - resistance)`.
            let seen = self.ops.entry("typed_damage").or_insert(json!(0));
            *seen = json!(seen.as_u64().unwrap_or(0) + 1);
            if immune { 0 } else { (raw - r).max(0) }
        } else {
            self.op("typed_damage", json!({"raw": raw, "resistance": r, "immune": immune}))?.as_i64().unwrap_or(0)
        };
        Ok(if half { applied / 2 } else { applied })
    }

    /// abilities.Turn.change: a form transition.
    fn change(&mut self, i: usize, name: &Value, reason: &str) -> R<()> {
        // roster.Turn.change: no switching into an item still on the ground.
        let sheets = Rc::clone(&self.sheets);
        let forms = &sheets[i]["card"]["forms"];
        let item = |k: &str| forms[k].get("item").cloned().unwrap_or_else(|| json!(k));
        let wanted = item(name.as_str().unwrap_or(""));
        if self.drops(i).keys().any(|k| item(k) == wanted) {
            return reject("retrieve item before switching");
        }
        let flying = self.travel(i, true) > 0.0;
        if &self.s["units"][i]["form"] != name {
            let previous = self.s["units"][i]["form"].clone();
            self.event(json!({"actor": i, "previous": previous, "transition": name, "reason": reason}));
            self.s["units"][i]["form"] = name.clone();
        }
        // Drawing a weapon with a disarm profile ends one disarmed status.
        let profiled = name.as_str().is_some_and(|n| {
            self.s["actors"][i].get("disarm_profiles").and_then(|p| p.get(n)).is_some()
        });
        if profiled {
            let Some(st) = self.s["units"][i].get_mut("statuses").and_then(Value::as_array_mut) else {
                return unsupported("statuses");
            };
            if let Some(p) = st.iter().position(|x| x == "disarmed") {
                st.remove(p);
            }
        }
        self.check_landing(i, flying)
    }

    /// roster.Turn.catfall_distance. Measures the reduction before damage dice.
    fn catfall_distance(&mut self, i: usize) -> R<i64> {
        let mode = self.mod_sum(i, "catfall");
        let disabled = self.disabled(i);
        if mode == 0 || (mode == 1 && disabled) {
            return Ok(0);
        }
        let dex = score_modifier(effective_score(
            &self.sheets[i]["card"], &self.s["units"][i]["mods"], "dex",
        )?);
        let agility_bonus = (dex + 3).max(0);
        let to_feet = |metres: i64| (metres as f64 / 0.3048).round() as i64;
        let mut reduction = if mode >= 2 { to_feet(agility_bonus) } else { 0 };
        let mut record = json!({"actor": i, "catfall": mode, "automatic": reduction});
        if mode == 1 {
            let roll = self.die(20)?;
            let total = roll + dex + self.check_mod(i, "dex");
            let degrees = (1 + (total - 15).div_euclid(2)).clamp(0, 10);
            reduction = to_feet(agility_bonus * degrees);
            record["roll"] = json!(roll);
            record["total"] = json!(total);
            record["dc"] = json!(15);
            record["degrees"] = json!(degrees);
        } else if !disabled {
            let tumble = self.s["actors"][i].get("tumble").cloned().or(self.sheet_tumble(i)?);
            if let Some(tumble) = tumble.and_then(|v| v.as_i64()) {
                let roll = self.die(20)?;
                let total = roll + tumble + self.skill_mod(i, "tumble") + 2;
                if total >= 15 {
                    reduction += 10;
                }
                record["roll"] = json!(roll);
                record["total"] = json!(total);
                record["dc"] = json!(15);
                record["tumble"] = json!(true);
            }
        }
        record["reduction"] = json!(reduction);
        self.event(record);
        Ok(reduction)
    }

    /// roster.Turn.check_landing: a creature that loses flight aloft falls
    /// to the ground below (no zones: nothing obstructs, no wall slows it),
    /// taking the scene's fall policy.
    fn check_landing(&mut self, i: usize, flying: bool) -> R<()> {
        let z = self.pos(i)[2];
        if !flying || self.travel(i, true) > 0.0 || z <= 0.0 {
            return Ok(());
        }
        let origin = self.s["actors"][i]["position"].clone();
        let fall = origin[2].clone();
        let ground = json!([origin[0].clone(), origin[1].clone(), 0]);
        if !self.clear(&origin, &ground, &["solid", "barrier"]) {
            return reject("flight lost above an obstruction; resolve landing surface");
        }
        // A wall to slide along slows the fall by the sheet's slow_fall_ft.
        let slow = if self.tagged(&origin, "wall_contact") && !self.disabled(i) {
            match self.sheets[i]["card"].get("slow_fall_ft") {
                None => json!(0),
                Some(v) if v.is_number() => v.clone(),
                Some(_) => return unsupported("slow fall other than a number"),
            }
        } else {
            json!(0)
        };
        let policy = self.s.get("fall_policy").cloned().unwrap_or(Value::Null);
        let catfall = if policy == json!("safe") { 0 } else { self.catfall_distance(i)? };
        let s = slow.as_f64().unwrap_or(0.0);
        let ints = is_int(&fall) && is_int(&slow);
        let drop = z - s - catfall as f64;
        let effective = if drop > 0.0 {
            if ints { json!(fall.as_i64().unwrap_or(0) - slow.as_i64().unwrap_or(0) - catfall) } else { json!(drop) }
        } else {
            json!(0)
        };
        let slow_fall = if z <= s { fall.clone() } else { slow.clone() };
        let dice = ((effective.as_f64().unwrap_or(0.0) / 10.0).floor() as i64).min(20);
        let physical = policy == json!("physical_d6");
        if dice != 0 && !(physical || policy == json!("safe")) {
            return reject("flight lost aloft; select scenario fall_policy physical_d6 or safe");
        }
        self.s["actors"][i]["position"] = ground.clone();
        self.event(json!({"actor": i, "fall": fall, "slow_fall": slow_fall, "effective_drop": effective, "landing": ground,
                          "policy": policy, "dice": if physical { dice } else { 0 }}));
        if dice != 0 && physical {
            self.effect(i, &json!({"op": "energy", "kind": "physical", "value": format!("{dice}d6")}))?;
        }
        Ok(())
    }

    /// abilities.Turn.lost: a status the form loses to moves it to another.
    fn lost(&mut self, i: usize, status: &str) -> R<()> {
        // roster.Turn.lost: a disarm the form loses to leaves the item where
        // the creature stands.
        if status == "disarmed" && self.form(i).get("lost").and_then(|l| l.get(status)).is_some() {
            let (id, form) = (self.ids[i].clone(), self.s["units"][i]["form"].as_str().unwrap_or("").to_string());
            let at = self.s["actors"][i]["position"].clone();
            let dropped = self.s.as_object_mut().expect("state").entry("dropped").or_insert_with(|| json!({}));
            dropped.as_object_mut().expect("dropped").entry(id).or_insert_with(|| json!({}))[form.as_str()] = at;
        }
        if let Some(next) = self.form(i).get("lost").and_then(|l| l.get(status)).cloned() {
            self.change(i, &next, status)?;
        }
        Ok(())
    }
    /// roster.Turn.held_disarm_profile: the held weapon a disarm contests.
    fn held_disarm_profile(&self, k: usize) -> Option<Value> {
        let unit = &self.s["units"][k];
        let disarmed = unit["statuses"].as_array().is_some_and(|s| s.contains(&json!("disarmed")));
        if disarmed || self.crippled(k, &json!("Arm/Weapon Hand")) {
            return None;
        }
        let form = unit["form"].as_str()?;
        self.s["actors"][k].get("disarm_profiles").and_then(|p| p.get(form)).cloned()
    }
    /// roster.Turn.disarm_available (no supported state has zones).
    fn disarm_available(&mut self, a: usize, d: usize) -> bool {
        a != d
            && self.present(a)
            && self.present(d)
            && !self.disabled(a)
            && self.sees(a, d)
            && dist(self.pos(a), self.pos(d)) <= self.s["actors"][a].get("reach").and_then(Value::as_f64).unwrap_or(5.0)
            && self.clear(&self.s["actors"][a]["position"], &self.s["actors"][d]["position"], &["solid", "barrier"])
            && self.held_disarm_profile(a).is_some()
            && self.held_disarm_profile(d).is_some()
            && !self.form(d).get("protected").and_then(Value::as_array).is_some_and(|p| p.contains(&json!("disarmed")))
    }
    /// roster.Turn.disarm_feat: the Improved Disarm receipt, if any.
    fn disarm_feat(&self, k: usize) -> R<Value> {
        let rows = self.sheets[k].get("feat_checks").and_then(Value::as_array).cloned().unwrap_or_default();
        let row = rows.into_iter().find(|r| {
            r["name"].as_str().is_some_and(|n| n.to_lowercase() == "improved disarm") && r["status"] == json!("pass")
        });
        match row.map(|r| r.get("sha256").cloned()) {
            None => Ok(Value::Null),
            Some(Some(Value::String(h))) if !h.is_empty() => Ok(json!(h)),
            Some(_) => unsupported("Improved Disarm receipt"),
        }
    }
    /// roster.Turn.disarm_contest: opposed held-weapon attacks.
    fn disarm_contest(&mut self, a: usize, d: usize, feat: Value, counter: bool) -> R<bool> {
        let size = |k: usize| self.s["actors"][k].get("disarm_size").and_then(Value::as_i64);
        let (Some(sa), Some(sd)) = (size(a), size(d)) else {
            return unsupported("disarm size");
        };
        let (Some(attack), Some(defense)) = (self.held_disarm_profile(a), self.held_disarm_profile(d)) else {
            return unsupported("disarm profile");
        };
        let expertise = |t: &Self, k: usize| t.s["units"][k].get("expertise").and_then(Value::as_i64).unwrap_or(0);
        let accuracy = [
            self.mod_sum(a, "accuracy") - expertise(self, a) + self.ability(a, "str")?,
            self.mod_sum(d, "accuracy") - expertise(self, d) + self.ability(d, "str")?,
        ];
        let faces = [self.die(20)?, self.die(20)?];
        let out = self.op(
            "disarm_contest",
            json!({
                "attacks": [attack["attack"], defense["attack"]],
                "grips": [attack["grip"], defense["grip"]],
                "size_difference": sa - sd,
                "accuracy": accuracy,
                "improved": !feat.is_null(),
                "locked": defense.get("locked") == Some(&json!(true)),
                "faces": faces,
            }),
        )?;
        let success = out[1].as_bool().unwrap_or(false);
        self.event(json!({
            "actor": a, "target": d, "disarm": if counter { "counter" } else { "attempt" },
            "faces": faces, "bonuses": out[0], "improved_disarm": feat, "success": success,
        }));
        if success {
            let unit = self.s["units"][d].as_object_mut().expect("unit");
            let statuses = unit.entry("statuses").or_insert_with(|| json!([]));
            statuses.as_array_mut().expect("statuses").push(json!("disarmed"));
            self.lost(d, "disarmed")?;
        }
        Ok(success)
    }
    /// roster.Turn.disarm: without Improved Disarm the attempt provokes the
    /// defender, and a failure invites a counter-disarm.
    fn disarm(&mut self, a: usize, d: usize) -> R<()> {
        let feat = self.disarm_feat(a)?;
        if feat.is_null() {
            let at = self.pos(a);
            let damage = self.provoke_threats(a, at, &mut Vec::new(), "disarm foe", Some(d), false)?;
            if !damage.is_empty() || !self.disarm_available(a, d) {
                self.event(json!({"actor": a, "target": d, "disarm": "interrupted"}));
                return Ok(());
            }
        }
        if self.disarm_contest(a, d, feat.clone(), false)? {
            return Ok(());
        }
        if feat.is_null()
            && self.s["actors"][d].get("counter_disarm") == Some(&json!(true))
            && self.disarm_available(d, a)
        {
            let theirs = self.disarm_feat(d)?;
            self.disarm_contest(d, a, theirs, true)?;
        }
        Ok(())
    }
    /// abilities.Turn.release: the holder lets go.
    fn release(&mut self, i: usize) {
        let Some(hold) = self.s["units"][i].as_object_mut().and_then(|u| u.remove("holding")) else {
            return;
        };
        let target = hold["target"].clone();
        if let Some(t) = target.as_u64().and_then(|t| self.s["units"].get_mut(t as usize)).and_then(Value::as_object_mut) {
            t.remove("held_by");
        }
        self.event(json!({"released": target, "actor": i}));
    }
    /// The card's ability modifier, floored as Python's // does.
    fn ability_mod(&self, k: usize, stat: &str) -> i64 {
        (self.sheets[k]["card"]["attributes"].get(stat).and_then(Value::as_i64).unwrap_or(10) - 10).div_euclid(2)
    }
    /// Forms whose item lies dropped for this creature.
    fn drops(&self, i: usize) -> Map<String, Value> {
        self.s["dropped"][self.ids[i].as_str()].as_object().cloned().unwrap_or_default()
    }

    /// roster.sheet_tumble: an explicit d20 Tumble total on a 3.5 or hybrid card.
    fn sheet_tumble(&self, k: usize) -> R<Option<Value>> {
        let card = &self.sheets[k]["card"];
        if !matches!(card["system"].as_str(), Some("35" | "hybrid")) {
            return Ok(None);
        }
        let found: Vec<&Value> = card["skills"]
            .as_object()
            .map(|m| m.iter().filter(|(k, _)| k.trim().to_lowercase() == "tumble").map(|(_, v)| v).collect())
            .unwrap_or_default();
        if found.len() > 1 {
            return reject("ambiguous Tumble totals");
        }
        match found.first() {
            None => Ok(None),
            Some(v) if is_int(v) => Ok(Some((*v).clone())),
            Some(_) => unsupported("Tumble total other than a whole number"),
        }
    }

    /// roster.Turn.tumble_roll: d20 + Tumble against 15 (or 25 through an
    /// occupied space), +2 per opponent already checked on this move.
    fn tumble_roll(&mut self, mover: usize, enemy: usize, origin: &Value, base: i64) -> R<bool> {
        let surface: Map<String, Value> = self.tumbling.surface.iter().map(|(k, v)| (k.clone(), json!(v))).collect();
        let dc = base + 2 * self.tumbling.checked.len() as i64 + self.tumbling.surface.iter().map(|(_, v)| v).sum::<i64>();
        if !self.tumbling.checked.contains(&enemy) {
            self.tumbling.checked.push(enemy);
        }
        let face = self.die(20)?;
        let sheet = self.sheet_tumble(mover)?;
        let scene = self.s["actors"][mover].get("tumble").cloned();
        let bonus = scene.clone().or(sheet.clone()).and_then(|v| v.as_i64()).unwrap_or(0);
        let skill_mod = self.skill_mod(mover, "tumble");
        let total = face + bonus + skill_mod - self.tumbling.penalty;
        let mut event = json!({
            "surface": surface,
            "speed_penalty": self.tumbling.penalty,
            "actor": mover,
            "opponent": self.ids[enemy],
            "origin": origin,
            "face": face,
            "tumble": total,
            "base_dc": base,
            "dc": dc,
            "success": total >= dc,
            "bonus": scene.clone().or(sheet.clone()).unwrap_or(Value::Null),
            "sheet_bonus": sheet.unwrap_or(Value::Null),
            "bonus_source": if scene.is_some() { "scene" } else { "sheet" },
            "source": TUMBLE_SOURCE,
        });
        if skill_mod != 0 {
            event["skill_mod"] = json!(skill_mod);
        }
        self.event(event);
        Ok(total >= dc)
    }

    /// abilities.Turn.power_blocker: a declared Power Attack cannot reach a
    /// direct melee profile without a category.
    fn power_blocker(&self, k: usize, effects: &[Value]) -> Option<String> {
        let amount = self.s["units"][k].get("power_attack").cloned().unwrap_or(json!(0));
        let list = amount.as_array().cloned();
        if list.as_ref().map_or(amount == json!(0), Vec::is_empty) {
            return None;
        }
        let mut remaining: Map<String, Value> = self.s["units"][k]["left"].as_object().cloned().unwrap_or_default();
        let mut cursor = 0usize;
        for (index, e) in effects.iter().enumerate() {
            if e["op"] != json!("profile") || e.get("ranged") == Some(&json!(true)) {
                continue;
            }
            if e.get("requires_limb").is_some_and(|l| !l.is_null() && self.crippled(k, l)) {
                continue;
            }
            let mut count = self.profile_offsets(k, e).map_or(1, |o| o.len());
            if let Some(paid) = e.get("paid_slot").and_then(Value::as_str) {
                let left = remaining.get(paid).and_then(Value::as_i64).unwrap_or(0);
                if left != 0 {
                    remaining.insert(paid.to_string(), json!(left - 1));
                    count += 1;
                }
            }
            let known = e.get("power_category").and_then(Value::as_str).is_some_and(|c| {
                matches!(c, "light" | "unarmed" | "natural" | "one_hand" | "two_hand")
            });
            if !known {
                for slot in cursor..cursor + count {
                    if let Some(l) = &list {
                        if slot >= l.len() || l[slot] == json!(0) {
                            continue;
                        }
                    }
                    return Some(format!(
                        "Power Attack needs an explicit melee category (effect {}, swing {})",
                        index + 1,
                        slot + 1
                    ));
                }
            }
            cursor += count;
        }
        None
    }

    /// roster.Turn.after_drop: Cleave (and Great Cleave once Cleave is used
    /// this round) swings at the nearest other enemy in reach. True when a
    /// swing was made, which ends the dropping profile.
    fn after_drop(&mut self, i: usize, j: usize, e: &Value, bonus: i64, exchange: i64, opportunity: bool) -> R<bool> {
        if e.get("ranged") == Some(&json!(true)) || self.disabled(i) || !self.present(i) {
            return Ok(false);
        }
        let mut feats: Map<String, Value> = Map::new();
        for row in self.sheets[i].get("feat_checks").and_then(Value::as_array).cloned().unwrap_or_default() {
            if row["status"] != json!("pass") {
                continue;
            }
            let Some(sha) = row.get("sha256").filter(|v| v.is_string()) else {
                return unsupported("feat receipt without a hash");
            };
            feats.insert(row["name"].as_str().unwrap_or("").to_lowercase(), sha.clone());
        }
        let declined = self.s.get("decline_cleave").and_then(Value::as_array).is_some_and(|l| l.contains(&json!(self.ids[i])));
        let used = self.s["units"][i].get("cleave_used") == Some(&json!(true));
        if !feats.contains_key("cleave") || declined || (used && !feats.contains_key("great cleave")) {
            return Ok(false);
        }
        if ["once", "contact", "on_hit", "ray_cl", "scale", "check_bonus", "touch", "nightmare"]
            .iter()
            .any(|k| e.get(*k).is_some_and(truthy))
        {
            self.event(json!({"actor": i, "cleave_skipped": "special profile requires a separate ordinary attack"}));
            return Ok(false);
        }
        let reach = e.get("max_range").and_then(Value::as_f64).map_or(self.reach(i), |r| r.min(self.reach(i)));
        let order = self.order();
        let origin = self.pos(i);
        let mut best: Option<(f64, usize, usize)> = None;
        for k in self.enemies(i) {
            if k == j || !self.sees(i, k) {
                continue;
            }
            let d = dist(origin, self.pos(k));
            if d > reach || !self.clear(&self.s["actors"][i]["position"], &self.s["actors"][k]["position"], &["solid", "barrier"]) {
                continue;
            }
            let rank = order.iter().position(|&x| x == k).unwrap_or(usize::MAX);
            if best.map_or(true, |(bd, br, _)| d < bd || (d == bd && rank < br)) {
                best = Some((d, rank, k));
            }
        }
        let Some((_, _, k)) = best else {
            return Ok(false);
        };
        let feat = if used { "great cleave" } else { "cleave" };
        self.s["units"][i]["cleave_used"] = json!(true);
        self.event(json!({
            "actor": i, "cleave": feat, "source": feats[feat], "dropped": self.ids[j],
            "next_target": self.ids[k], "bonus": bonus,
        }));
        // roster.after_drop: Cleave is one extra swing, never the routine.
        let mut extra = e.clone();
        extra["offsets"] = json!([0]);
        if let Some(m) = extra.as_object_mut() {
            for key in ["_spent_slot", "paid_slot", "extra_slots", "flurry_slots"] {
                m.remove(key);
            }
        }
        extra["_cleave_bonus"] = json!(bonus);
        extra["_cleave_exchange"] = json!(exchange);
        let prior = (self.pair, self.target);
        let partners = self.partner.clone();
        self.pair = Some((i, k));
        self.bind(i, k);
        let result = self.profile(i, &extra, opportunity);
        (self.pair, self.target) = prior;
        self.restore_partners(partners);
        result?;
        Ok(true)
    }


    /// abilities.Turn.feat_receipt: the first passed row of that name. A
    /// receipt whose hash is empty grants nothing, as in the reference.
    fn feat_receipt(&self, k: usize, name: &str) -> R<Option<String>> {
        let rows = self.sheets[k].get("feat_checks").and_then(Value::as_array).cloned().unwrap_or_default();
        for row in rows {
            if row["name"].as_str().is_some_and(|n| n.to_lowercase() == name.to_lowercase()) && row["status"] == json!("pass") {
                return match row.get("sha256") {
                    Some(Value::String(s)) => Ok((!s.is_empty()).then(|| s.clone())),
                    _ => unsupported("Mobility receipt"),
                };
            }
        }
        Ok(None)
    }

    /// Location, severity and consequence, applied to the defender.
    fn critical_table(&mut self, j: usize, packet: i64, fixed_location: Option<&str>) -> R<Value> {
        let mut faces = Vec::new();
        let location = if let Some(location) = fixed_location {
            location.to_string()
        } else {
            loop {
                let face = self.die(10)?;
                faces.push(face);
                let found = self.op(
                    "location",
                    json!({"face": face, "no_head": self.nb(j, "no_head"), "no_neck": self.nb(j, "no_neck")}),
                )?;
                if let Some(l) = found.as_str() {
                    break l.to_string();
                }
            }
        };
        let severity = self.die(6)?;
        let label = SEVERITY[match severity.clamp(1, 7) {
            1 | 2 => 0,
            3 | 4 => 1,
            5 | 6 => 2,
            _ => 3,
        }];
        let consequence = critical::consequence(
            &location,
            severity,
            packet.max(0) as u64,
            self.ni(j, "max_hp").max(0) as u64,
            self.nb(j, "no_brain"),
        )
        .map_err(Stop::Rejected)?;
        let seen = self.ops.entry("critical").or_insert(json!(0));
        *seen = json!(seen.as_u64().unwrap_or(0) + 1);
        match consequence["effect"].as_str() {
            Some("incapacitated") => {
                let expiry = self.op(
                    "apply",
                    json!({"completed": self.nat(j, "own_turns_completed"), "active": self.nb(j, "own_turn_active")}),
                )?;
                self.set_nat(j, "incapacitated", json!(true));
                self.set_nat(j, "critical_expires_after_own_turn", expiry);
            }
            Some("crippled") => {
                let limbs = self.op(
                    "cripple",
                    json!({"limbs": self.nat(j, "crippled"), "location": consequence["limb"]}),
                )?;
                self.set_nat(j, "crippled", limbs);
            }
            _ => {}
        }
        Ok(json!({
            "location_rolls_d10": faces,
            "location_d10": faces.last(),
            "location": location,
            "severity_d6": severity,
            "strike_to_injure_bonus": 0,
            "severity_total": severity,
            "severity": label,
            "consequence": consequence,
        }))
    }
}
