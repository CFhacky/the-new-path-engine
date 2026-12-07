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
//! Supported slice: two actors on opposing teams whose sheets hold ordinary
//! melee `profile` abilities and a hybrid Parry, with no modifiers, forms,
//! senses, terrain, movement or reaction rules. Resource pools are supported
//! with their upkeep, availability and costs. A caster may cast a provoking
//! spell (`cast a spell (1 action casting time)` / `use spell-like ability`)
//! as its main action: an adjacent enemy with an opportunity rule takes its
//! attack of opportunity, damage forces a Concentration check (DC 10 +
//! damage + spell level), the slot is kept if the attack disables the caster,
//! lost on a failed check and spent when the spell resolves. A resolved
//! single-target `energy` effect (spell resistance, packets, typed damage)
//! runs in the kernel. Ranged profiles, summoning, other full-round casting,
//! Ready-based interruption and an energy drop to zero HP stay unsupported.
//! Anything else returns `{"unsupported": reason}` before the turn starts,
//! or at the step that needs it (always before a die is drawn for it), so a
//! test can never pass by handing execution back to Python.
//!
//! Replies: `{"state", "log", "checkpoints", "transitions"}` for an accepted
//! turn; `{"rejected", "checkpoints", "transitions"}` for a declaration the
//! rules refuse (the caller's state is untouched); `{"unsupported"}`.
//! Checkpoints follow `scripts/event_trace.py`, so the Python combat log can
//! record and render a kernel turn exactly as it records a Python one.

use std::collections::HashMap;

use serde_json::{json, Map, Value};

use crate::{critical, transitions};

pub enum Stop {
    Rejected(String),
    Unsupported(String),
}

type R<T> = Result<T, Stop>;

fn reject<T>(why: impl Into<String>) -> R<T> {
    Err(Stop::Rejected(why.into()))
}

fn unsupported<T>(why: impl Into<String>) -> R<T> {
    Err(Stop::Unsupported(why.into()))
}

const STATE_KEYS: [&str; 13] = [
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
];
const CARD_KEYS: [&str; 21] = [
    "name", "system", "status", "scope", "source", "reviewed", "hp", "max_hp", "ac", "touch",
    "dr", "sr", "defense", "initiative", "bab", "saves", "skills", "abilities", "omitted", "pools",
    "policy",
];
const UNIT_KEYS: [&str; 20] = [
    "flat_footed",
    "form",
    "fatigue",
    "committed",
    "native",
    "left",
    "spent",
    "cool",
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
const PROFILE_KEYS: [&str; 7] = [
    "op",
    "accuracy",
    "dice",
    "bonus",
    "critical",
    "multiplier",
    "power_category",
];
const RULE_KEYS: [&str; 8] = [
    "time",
    "effects",
    "manual",
    "verbal",
    "cost",
    "provokes",
    "needs_sight",
    "full_round",
];
const RULE_FLAGS: [&str; 4] = ["manual", "verbal", "needs_sight", "full_round"];
/// The provoking actions of skill_check.ACTIONS_TABLE the slice resolves.
const PROVOKING: [&str; 2] = ["cast a spell (1 action casting time)", "use spell-like ability"];
const ACTION_SOURCE: &str = "PH p.133-160";
const ENERGY_KEYS: [&str; 9] = [
    "op",
    "value",
    "packets",
    "max_range",
    "target",
    "kind",
    "cl",
    "sr",
    "condition",
];
const ACTOR_KEYS: [&str; 8] = [
    "id",
    "team",
    "position",
    "speed",
    "spells",
    "standard",
    "opportunity",
    "flat_footed",
];
const RESETS: [&str; 5] = ["round", "turn", "encounter", "day", "manual"];
/// Every declaration key the roster accepts (roster.py `run`).
const DECLARATIONS: [&str; 23] = [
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
];
const SUPPORTED_DECLARATIONS: [&str; 5] = ["main", "swift", "target", "power_attack", "expertise"];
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
            Some(f) if n.is_f64() && f.fract() == 0.0 && f.abs() < 1e16 => format!("{f:.1}"),
            _ => n.to_string(),
        },
        Value::String(s) => format!("'{}'", s.replace('\\', "\\\\").replace('\'', "\\'")),
        Value::Array(a) => format!("[{}]", a.iter().map(py_repr).collect::<Vec<_>>().join(", ")),
        Value::Object(m) => format!(
            "{{{}}}",
            m.iter()
                .map(|(k, v)| format!("'{}': {}", k, py_repr(v)))
                .collect::<Vec<_>>()
                .join(", ")
        ),
    }
}

/// Python `str`.
fn py_str(v: &Value) -> String {
    match v {
        Value::String(s) => s.clone(),
        _ => py_repr(v),
    }
}

fn is_int(v: &Value) -> bool {
    v.is_i64() || v.is_u64()
}

/// `sheets.integer`: an exact int in range, else the reference message.
fn integer(v: &Value, low: i64, high: i64) -> R<i64> {
    match v.as_i64() {
        Some(x) if is_int(v) && low <= x && x <= high => Ok(x),
        _ => reject(format!("expected integer {low}..{high}, got {}", py_repr(v))),
    }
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

pub fn resolve(line: &str) -> Result<Value, String> {
    let v: Value = serde_json::from_str(line).map_err(|e| e.to_string())?;
    if v.get("version") != Some(&json!(1))
        || !matches!(
            v.get("scope").and_then(Value::as_str),
            Some("simulation" | "replay")
        )
    {
        return Err("unsupported protocol or scope".into());
    }
    let turn = v
        .get("turn")
        .and_then(Value::as_object)
        .ok_or("turn request needs a state and a plan")?;
    if turn.keys().any(|k| k != "state" && k != "plan") {
        return Err("unknown turn request field".into());
    }
    let state = turn.get("state").cloned().ok_or("turn request needs a state")?;
    let plan = match turn.get("plan") {
        None | Some(Value::Null) => Map::new(),
        Some(Value::Object(m)) => m.clone(),
        Some(_) => return Err("a declaration must be a mapping".into()),
    };
    Ok(run(state, plan))
}

pub fn run(state: Value, plan: Map<String, Value>) -> Value {
    let mut t = match Turn::new(state) {
        Ok(t) => t,
        Err(Stop::Unsupported(why)) => return json!({ "unsupported": why }),
        Err(Stop::Rejected(why)) => return json!({"rejected": why, "checkpoints": []}),
    };
    t.checkpoint("begin", Value::Object(plan.clone()));
    match t.turn(plan) {
        Ok(log) => {
            t.checkpoint("end", log.clone());
            json!({"state": t.s, "log": log, "checkpoints": t.checkpoints, "transitions": t.ops})
        }
        Err(Stop::Rejected(why)) => {
            t.checkpoint("exception", json!({"type": "ValueError", "message": why}));
            json!({"rejected": why, "checkpoints": t.checkpoints, "transitions": t.ops})
        }
        Err(Stop::Unsupported(why)) => json!({ "unsupported": why }),
    }
}

struct Turn {
    s: Value,
    n: usize,
    i: usize,
    round: i64,
    ids: Vec<String>,
    target: Option<usize>,
    events: Vec<Value>,
    dice: Vec<Value>,
    checkpoints: Vec<Value>,
    depth: u32,
    swift: bool,
    trace: bool,
    ops: Map<String, Value>,
    /// Per sheet: rules the kernel validates and checks for eligibility but
    /// does not resolve, with the unsupported reason given when one is used.
    deferred: Vec<HashMap<String, String>>,
}

impl Turn {
    fn new(mut s: Value) -> R<Turn> {
        let state = match s.as_object() {
            Some(m) => m,
            None => return unsupported("state must be a mapping"),
        };
        for k in state.keys() {
            if !STATE_KEYS.contains(&k.as_str()) {
                return unsupported(format!("state key {k}"));
            }
        }
        if !state.get("tape").is_some_and(Value::is_array) {
            return unsupported("dice without a retained tape");
        }
        let units = state.get("units").and_then(Value::as_array).map_or(0, Vec::len);
        let actors = state.get("actors").and_then(Value::as_array).map_or(0, Vec::len);
        let sheets = state.get("sheets").and_then(Value::as_array).map_or(0, Vec::len);
        let order: Vec<usize> = state
            .get("order")
            .and_then(Value::as_array)
            .map(|o| o.iter().filter_map(|x| x.as_u64().map(|x| x as usize)).collect())
            .unwrap_or_default();
        if units != 2 || actors != 2 || sheets != 2 || order.len() != 2 || order.iter().any(|&k| k >= 2) {
            return unsupported("roster size other than one opposing pair");
        }
        let index = match state.get("index").and_then(Value::as_u64) {
            Some(x) => x,
            None => return unsupported("turn index"),
        };
        if state.get("escaped").and_then(Value::as_array).map_or(true, |e| !e.is_empty()) {
            return unsupported("escaped actors");
        }
        if !state
            .get("score")
            .and_then(Value::as_array)
            .is_some_and(|x| x.len() == 2 && x.iter().all(Value::is_i64))
        {
            return unsupported("score");
        }
        let trace = match state.get("trace_choices") {
            None => false,
            Some(Value::Bool(b)) => *b,
            Some(_) => return unsupported("trace_choices flag"),
        };
        let mut ids = Vec::new();
        let mut teams = Vec::new();
        for a in state["actors"].as_array().into_iter().flatten() {
            let a = match a.as_object() {
                Some(a) => a,
                None => return unsupported("actor record"),
            };
            if let Some(k) = a.keys().find(|k| !ACTOR_KEYS.contains(&k.as_str())) {
                return unsupported(format!("actor key {k}"));
            }
            let (Some(id), Some(team)) = (a.get("id").and_then(Value::as_str), a.get("team").and_then(Value::as_str))
            else {
                return unsupported("actor id or team");
            };
            if !a
                .get("position")
                .and_then(Value::as_array)
                .is_some_and(|p| p.len() == 3 && p.iter().all(Value::is_i64))
            {
                return unsupported("non-integer position");
            }
            ids.push(id.to_string());
            teams.push(team.to_string());
        }
        if teams[0] == teams[1] || ids[0] == ids[1] {
            return unsupported("actors on one team");
        }
        let mut deferred = Vec::new();
        for sheet in state["sheets"].as_array().into_iter().flatten() {
            deferred.push(Self::check_sheet(sheet)?);
        }
        for k in 0..2 {
            Self::check_unit(&state["units"][k], &state["sheets"][k]["card"])?;
        }
        for k in 0..2 {
            Self::check_actor(&state["actors"][k], &state["sheets"][k], &deferred[k])?;
        }
        let i = order[(index % 2) as usize];
        // Defender.__post_init__ normalisation.
        for k in 0..2 {
            let native = &mut s["units"][k]["native"];
            if native["max_hp"].is_null() {
                native["max_hp"] = native["hp"].clone();
            }
            if native["incapacitated"] == json!(true) && native["critical_expires_after_own_turn"].is_null() {
                native["critical_expires_after_own_turn"] =
                    json!(native["own_turns_completed"].as_i64().unwrap_or(0) + 1);
            }
        }
        Ok(Turn {
            s,
            n: 2,
            i,
            round: 1 + (index / 2) as i64,
            ids,
            target: None,
            events: Vec::new(),
            dice: Vec::new(),
            checkpoints: Vec::new(),
            depth: 0,
            swift: false,
            trace,
            ops: Map::new(),
            deferred,
        })
    }

    /// Actor fields the slice reads: speed, spell records, standard actions,
    /// the opportunity rule and a declared flat-footed opening.
    fn check_actor(a: &Value, sheet: &Value, deferred: &HashMap<String, String>) -> R<()> {
        let rules = &sheet["rules"];
        let main_rule = |n: &Value| n.as_str().is_some_and(|n| rules[n]["time"] == json!("main"));
        if let Some(speed) = a.get("speed") {
            if !(is_int(speed) && speed.as_i64().is_some_and(|x| x >= 0)) {
                return unsupported("actor speed");
            }
        }
        if let Some(spells) = a.get("spells") {
            let ok = spells.as_object().is_some_and(|m| {
                m.iter().all(|(name, rec)| {
                    rules.get(name).is_some()
                        && rec.as_object().is_some_and(|r| {
                            r.len() == 2
                                && r.get("level").is_some_and(|l| is_int(l) && l.as_i64().is_some_and(|l| l >= 0))
                                && r.get("concentration").is_some_and(|c| c.is_i64())
                        })
                })
            });
            if !ok {
                return unsupported("spell record");
            }
        }
        if let Some(standard) = a.get("standard") {
            if !standard.as_array().is_some_and(|s| s.iter().all(main_rule)) {
                return unsupported("standard actions");
            }
        }
        match a.get("opportunity") {
            None => {}
            Some(Value::Object(_)) => return unsupported("opportunity by form"),
            Some(Value::String(name))
                if !deferred.contains_key(name)
                    && rules[name.as_str()]["effects"][0]["op"] == json!("profile") => {}
            Some(_) => return unsupported("opportunity rule"),
        }
        if a.get("flat_footed").is_some_and(|f| f != &json!(true)) {
            return unsupported("flat-footed flag");
        }
        for (name, rule) in rules.as_object().into_iter().flatten() {
            if rule.get("provokes").is_some() && a["spells"].get(name).is_none() {
                return unsupported("provoking magic without concentration data");
            }
        }
        Ok(())
    }

    fn check_sheet(sheet: &Value) -> R<HashMap<String, String>> {
        let card = match sheet.get("card").and_then(Value::as_object) {
            Some(c) => c,
            None => return unsupported("sheet without a card"),
        };
        if let Some(k) = card.keys().find(|k| !CARD_KEYS.contains(&k.as_str())) {
            return unsupported(format!("card key {k}"));
        }
        let nonneg = |v: &Value| is_int(v) && v.as_i64().is_some_and(|x| x >= 0);
        let pools = match card.get("pools").and_then(Value::as_object) {
            Some(p) => p,
            None => return unsupported("resource pools"),
        };
        for (k, p) in pools {
            let ok = p.as_object().is_some_and(|p| {
                p.keys().all(|x| matches!(x.as_str(), "max" | "reset" | "regen"))
                    && p.get("max").is_some_and(nonneg)
                    && p.get("reset").map_or(true, |r| r.as_str().is_some_and(|r| RESETS.contains(&r)))
                    && p.get("regen").map_or(true, nonneg)
            });
            if !ok {
                return unsupported(format!("resource pool {k}"));
            }
        }
        if !card.get("bab").is_some_and(Value::is_i64) {
            return unsupported("base attack bonus");
        }
        if !card.get("sr").map_or(true, Value::is_i64) {
            return unsupported("spell resistance");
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
        let mut deferred = HashMap::new();
        for (name, rule) in rules {
            let rule = match rule.as_object() {
                Some(r) => r,
                None => return unsupported(format!("rule {name}")),
            };
            if let Some(k) = rule.keys().find(|k| !RULE_KEYS.contains(&k.as_str())) {
                return unsupported(format!("rule key {k} on {name}"));
            }
            if RULE_FLAGS.iter().any(|f| rule.get(*f).is_some_and(|v| !v.is_boolean())) {
                return unsupported(format!("rule flags on {name}"));
            }
            if let Some(cost) = rule.get("cost") {
                if !cost.as_object().is_some_and(|c| c.iter().all(|(p, n)| pools.contains_key(p) && nonneg(n))) {
                    return unsupported(format!("cost on {name}"));
                }
            }
            if let Some(p) = rule.get("provokes") {
                if !p.as_str().is_some_and(|p| PROVOKING.contains(&p)) {
                    return unsupported(format!("provoking action {} on {name}", py_str(p)));
                }
            }
            if rule.get("time").and_then(Value::as_str) != Some("main") {
                return unsupported(format!("rule timing other than main on {name}"));
            }
            let effects = rule.get("effects").and_then(Value::as_array);
            let Some([e]) = effects.map(Vec::as_slice) else {
                return unsupported(format!("rule {name} with other than one effect"));
            };
            let e = match e.as_object() {
                Some(e) => e,
                None => return unsupported(format!("effect on {name}")),
            };
            if !e.get("max_range").map_or(true, nonneg) {
                return unsupported(format!("effect range on {name}"));
            }
            let op = e.get("op").map(py_str).unwrap_or_default();
            if op == "profile" && e.get("ranged") == Some(&json!(true)) {
                deferred.insert(name.clone(), format!("ranged profile on {name}"));
                continue;
            }
            if op == "summon" {
                deferred.insert(name.clone(), format!("summoning on {name}"));
                continue;
            }
            if rule.get("full_round") == Some(&json!(true)) {
                deferred.insert(name.clone(), format!("full-round casting on {name}"));
                continue;
            }
            if op == "energy" {
                if !Self::energy_shape(e) {
                    return unsupported(format!("energy shape on {name}"));
                }
                continue;
            }
            if op != "profile" {
                return unsupported(format!("effect {op} on {name}"));
            }
            if let Some(k) = e.keys().find(|k| !PROFILE_KEYS.contains(&k.as_str())) {
                return unsupported(format!("profile key {k} on {name}"));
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
        }
        Ok(deferred)
    }

    /// A single-target energy effect the kernel resolves: no save, area,
    /// bypass or physical damage, and a value that can never be negative.
    fn energy_shape(e: &Map<String, Value>) -> bool {
        let positive = |v: &Value| is_int(v) && v.as_i64().is_some_and(|x| x >= 1);
        let value_ok = match e.get("value") {
            None => true,
            Some(Value::String(s)) => {
                parse_dice(s).is_some_and(|(count, sides, modifier)| sides >= 1 && count + modifier >= 0)
            }
            Some(v) => is_int(v) && v.as_i64().is_some_and(|x| x >= 0),
        };
        let sr = match e.get("sr") {
            None | Some(Value::Bool(false)) => true,
            Some(Value::Bool(true)) => e.get("cl").is_some_and(Value::is_i64),
            Some(_) => false,
        };
        e.keys().all(|k| ENERGY_KEYS.contains(&k.as_str()))
            && e.get("target") == Some(&json!("other"))
            && e.get("kind").and_then(Value::as_str).is_some_and(|k| k != "physical")
            && value_ok
            && e.get("packets").map_or(true, positive)
            && e.get("max_range").map_or(true, positive)
            && e.get("cl").map_or(true, Value::is_i64)
            && e.get("condition").map_or(true, Value::is_string)
            && sr
    }

    fn check_unit(unit: &Value, card: &Value) -> R<()> {
        let u = match unit.as_object() {
            Some(u) => u,
            None => return unsupported("unit record"),
        };
        if let Some(k) = u.keys().find(|k| !UNIT_KEYS.contains(&k.as_str())) {
            return unsupported(format!("unit key {k}"));
        }
        let empty_list = |k: &str| u.get(k).is_some_and(|v| v.as_array().is_some_and(Vec::is_empty));
        let empty_map = |k: &str| u.get(k).is_some_and(|v| v.as_object().is_some_and(Map::is_empty));
        if !u.get("form").is_some_and(Value::is_null) {
            return unsupported("forms");
        }
        if !empty_list("mods") {
            return unsupported("active modifiers");
        }
        if !empty_list("statuses") || !empty_list("spent") || !empty_map("cool") {
            return unsupported("statuses, spent abilities or cooldowns");
        }
        let pools = card["pools"].as_object().cloned().unwrap_or_default();
        let balances = u.get("left").and_then(Value::as_object).is_some_and(|l| {
            l.len() == pools.len()
                && pools
                    .keys()
                    .all(|k| l.get(k).is_some_and(|v| is_int(v) && v.as_i64().is_some_and(|x| x >= 0)))
        });
        if !balances {
            return unsupported("pool balances");
        }
        if u.get("flat_footed").is_some_and(|f| f != &json!(true)) {
            return unsupported("flat-footed flag");
        }
        if !u.get("opportunity_source").map_or(true, Value::is_null) {
            return unsupported("opportunity source");
        }
        if u.get("fatigue") != Some(&json!(0)) {
            return unsupported("fatigue");
        }
        if let Some(d) = u.get("dreams") {
            if !d.as_object().is_some_and(|d| d.values().all(|v| v.as_object().is_some_and(Map::is_empty))) {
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
        if f("nonlethal") != json!(0) {
            return unsupported("nonlethal damage");
        }
        for k in ["all_out", "is_mob", "no_head", "no_neck", "no_brain", "critical_immune", "leader_down"] {
            if f(k) != json!(false) {
                return unsupported(format!("defender {k}"));
            }
        }
        if !f("stance").is_null() || f("stance_defense_delta") != json!(0) {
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
        &self.s["units"][k]["native"][f]
    }
    fn ni(&self, k: usize, f: &str) -> i64 {
        self.nat(k, f).as_i64().unwrap_or(0)
    }
    fn nb(&self, k: usize, f: &str) -> bool {
        self.nat(k, f).as_bool().unwrap_or(false)
    }
    fn set_nat(&mut self, k: usize, f: &str, v: Value) {
        self.s["units"][k]["native"][f] = v;
    }
    fn name(&self, k: usize) -> String {
        py_str(self.nat(k, "name"))
    }
    fn team(&self, k: usize) -> &str {
        self.s["actors"][k]["team"].as_str().unwrap_or("")
    }
    fn rule(&self, k: usize, name: &str) -> &Value {
        &self.s["sheets"][k]["rules"][name]
    }
    fn policy(&self, k: usize) -> Vec<String> {
        self.s["sheets"][k]["card"]["policy"]
            .as_array()
            .map(|p| p.iter().filter_map(|x| x.as_str().map(String::from)).collect())
            .unwrap_or_default()
    }
    fn dist(&self, a: usize, b: usize) -> f64 {
        let p = |k: usize, c: usize| self.s["actors"][k]["position"][c].as_i64().unwrap_or(0) as f64;
        // Integer coordinates: the sum is exact, so one correctly rounded
        // square root equals Python's math.dist.
        (0..3).map(|c| (p(a, c) - p(b, c)).powi(2)).sum::<f64>().sqrt()
    }

    /// roster.Turn.alive: positive HP, not conceded, not escaped.
    fn alive(&self, k: usize) -> bool {
        self.ni(k, "hp") > 0 && self.s["units"][k]["conceded"] != json!(true)
    }
    /// roster.Turn.present (no delayed arrivals in the slice).
    fn present(&self, k: usize) -> bool {
        self.alive(k)
    }
    /// abilities.Turn.disabled (no modifiers or nonlethal damage in the slice).
    fn disabled(&self, k: usize) -> bool {
        self.nb(k, "incapacitated")
    }
    /// roster.Turn.done. Records the winner once one side is left.
    fn done(&mut self) -> bool {
        let mut teams: Vec<String> = Vec::new();
        for k in 0..self.n {
            let team = self.team(k).to_string();
            if self.alive(k) && !teams.contains(&team) {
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
        if k == self.i {
            self.target
        } else {
            Some(self.i)
        }
    }
    fn enemies(&self, k: usize) -> Vec<usize> {
        let order: Vec<usize> = self.s["order"]
            .as_array()
            .map(|o| o.iter().filter_map(|x| x.as_u64().map(|x| x as usize)).collect())
            .unwrap_or_default();
        order
            .into_iter()
            .filter(|&j| self.present(j) && self.team(j) != self.team(k))
            .collect()
    }
    /// roster.Turn.sees: with no terrain, senses, planes or invisibility in
    /// the slice, every present creature is seen.
    fn sees(&self, _a: usize, _b: usize) -> bool {
        true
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
        }
    }

    /// The card's pools in card order: (key, max, reset, regen).
    fn pool_specs(&self, k: usize) -> Vec<(String, i64, String, i64)> {
        self.s["sheets"][k]["card"]["pools"]
            .as_object()
            .into_iter()
            .flatten()
            .map(|(key, p)| {
                (
                    key.clone(),
                    p["max"].as_i64().unwrap_or(0),
                    p.get("reset").and_then(Value::as_str).unwrap_or("manual").to_string(),
                    p.get("regen").and_then(Value::as_i64).unwrap_or(0),
                )
            })
            .collect()
    }

    fn write_pools(&mut self, k: usize, specs: &[(String, i64, String, i64)], balances: &Value) {
        for ((key, ..), n) in specs.iter().zip(balances.as_array().cloned().unwrap_or_default()) {
            self.s["units"][k]["left"][key.as_str()] = n;
        }
    }

    /// abilities.commit_ability for a rule's cost (no cooldown or preparation
    /// in the slice); balances are written back in cost order.
    fn pay(&mut self, k: usize, cost: &Value) -> R<()> {
        let Some(cost) = cost.as_object().filter(|c| !c.is_empty()).cloned() else {
            return Ok(());
        };
        let pools: Vec<Value> = cost
            .iter()
            .map(|(p, n)| json!([self.s["units"][k]["left"][p.as_str()], n]))
            .collect();
        let out = self.op(
            "commit_ability",
            json!({"turns": self.s["units"][k]["turns"], "cooldown": 0, "prepared": false, "pools": pools}),
        )?;
        for ((p, _), b) in cost.iter().zip(out[0].as_array().cloned().unwrap_or_default()) {
            self.s["units"][k]["left"][p.as_str()] = b;
        }
        Ok(())
    }

    // ------------------------------------------------------------ kernel

    /// A kernel transition, counted by name.
    fn op(&mut self, name: &str, mut args: Value) -> R<Value> {
        args["op"] = json!(name);
        let seen = self.ops.entry(name).or_insert(json!(0));
        *seen = json!(seen.as_u64().unwrap_or(0) + 1);
        transitions::apply(args).map_err(Stop::Rejected)
    }

    /// One die from the retained tape, with the reference error text.
    fn die(&mut self, n: i64) -> R<i64> {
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
        let mut state = self.s.as_object().cloned().unwrap_or_default();
        for k in ["sheets", "tape", "bundles"] {
            state.remove(k);
        }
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

    fn turn(&mut self, plan: Map<String, Value>) -> R<Value> {
        let i = self.i;
        // roster.Turn.run: declaration checks, in the reference order.
        if plan.keys().any(|k| !DECLARATIONS.contains(&k.as_str())) {
            return reject("unknown declaration");
        }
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
        // abilities.Turn.run
        if self.done() {
            return reject("encounter already over");
        }
        // Round upkeep at the first turn of a round.
        if self.s["index"].as_u64().unwrap_or(0) % self.n as u64 == 0 {
            for j in 0..self.n {
                if let Some(u) = self.s["units"][j].as_object_mut() {
                    u.remove("cleave_used");
                }
                if !self.present(j) {
                    continue;
                }
                let specs = self.pool_specs(j);
                let pools: Vec<Value> = specs
                    .iter()
                    .map(|(k, max, reset, _)| json!([self.s["units"][j]["left"][k.as_str()], max, reset]))
                    .collect();
                let up = self.op(
                    "round_upkeep",
                    json!({
                        "reactions": self.s["sheets"][j]["card"].get("reactions").cloned().unwrap_or(json!(1)),
                        "opportunity_max": self.s["units"][j]["opportunity_max"],
                        "hp": self.ni(j, "hp"),
                        "max_hp": self.ni(j, "max_hp"),
                        "recovery": 0,
                        "pools": pools,
                    }),
                )?;
                if up["restored"] != json!(0) {
                    return unsupported("recovery");
                }
                self.s["units"][j]["reactions"] = up["reactions"].clone();
                self.s["units"][j]["opportunity_left"] = up["opportunity_left"].clone();
                self.write_pools(j, &specs, &up["pools"]);
            }
        }
        if !self.present(i) {
            return unsupported("absent actor's turn");
        }
        // A declared flat-footed opening ends when the creature first acts.
        if let Some(u) = self.s["units"][i].as_object_mut() {
            u.remove("flat_footed");
        }
        // Turn upkeep, start-of-turn expiry (no modifiers), then the own turn.
        let specs = self.pool_specs(i);
        let pools: Vec<Value> = specs
            .iter()
            .map(|(k, max, reset, regen)| json!([self.s["units"][i]["left"][k.as_str()], max, reset, regen]))
            .collect();
        let up = self.op(
            "turn_upkeep",
            json!({"turns": self.s["units"][i]["turns"], "swift_debt": self.s["units"][i]["swift_debt"], "pools": pools}),
        )?;
        self.write_pools(i, &specs, &up["pools"]);
        self.s["units"][i]["turns"] = up["turns"].clone();
        self.s["units"][i]["parries"] = json!(0);
        self.s["units"][i]["committed"] = json!(false);
        self.swift = up["swift"].as_bool().unwrap_or(false);
        self.s["units"][i]["swift_debt"] = up["swift_debt"].clone();
        let skipped = self.begin_own_turn(i)? || self.disabled(i);
        if skipped && self.trace {
            let causes: Vec<&str> = if self.nb(i, "incapacitated") { vec!["incapacitated"] } else { vec![] };
            self.event(json!({"actor": i, "turn_suppression": causes}));
        }
        // Combat Expertise and Power Attack declarations.
        let bab = self.s["sheets"][i]["card"]["bab"].as_i64().unwrap_or(0);
        let expertise = integer(plan.get("expertise").unwrap_or(&json!(0)), 0, 5_i64.min(bab.max(0)))?;
        if expertise != 0 {
            // No supported rule is a named melee attack action.
            return reject("Combat Expertise requires a named melee attack action");
        }
        let amount = plan.get("power_attack").cloned().unwrap_or(json!(0));
        if amount.is_array() {
            return reject("sheet does not grant per-swing Power Attack");
        }
        if integer(&amount, 0, bab.max(0))? != 0 {
            if skipped {
                return reject("cannot declare Power Attack on a lost turn");
            }
            let qualified = self.s["sheets"][i]
                .get("feat_checks")
                .and_then(Value::as_array)
                .is_some_and(|rows| {
                    rows.iter().any(|r| {
                        r["name"].as_str().is_some_and(|n| n.to_lowercase() == "power attack")
                            && r["status"] == json!("pass")
                    })
                });
            if qualified {
                return unsupported("Power Attack");
            }
            return reject("requires qualified Power Attack");
        }
        self.target = None;
        if !skipped && !self.done() {
            self.prepare_action(&plan)?;
            self.fire(i, "start", None)?;
            for w in ["swift", "main"] {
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
            self.fire(i, "end", None)?;
        }
        // Opponents' end-of-turn windows.
        if self.present(i) {
            for j in self.enemies(i) {
                self.bind(i, j);
                self.fire(j, "opponent_end", None)?;
            }
        }
        self.end_own_turn(i)?;
        let index = self.s["index"].as_u64().unwrap_or(0);
        self.s["index"] = json!(index + 1);
        self.done();
        Ok(json!({
            "actor": i,
            "skipped": skipped,
            "dice": self.dice,
            "events": self.events,
            "round": self.round,
            "id": self.ids[i],
        }))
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

    /// roster.Turn.prepare_action, without movement: choose and bind the target.
    fn prepare_action(&mut self, plan: &Map<String, Value>) -> R<()> {
        let i = self.i;
        let enemies: Vec<usize> = self.enemies(i).into_iter().filter(|&j| self.sees(i, j)).collect();
        let j = if let Some(t) = plan.get("target") {
            match t.as_str().and_then(|t| self.ids.iter().position(|x| x == t)) {
                Some(k) if enemies.contains(&k) => k,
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
            return unsupported("no visible opponent");
        };
        self.bind(i, j);
        let distance = self.dist(i, j);
        self.event(json!({"actor": i, "target_id": self.ids[j], "distance": distance}));
        Ok(())
    }

    /// Why `name` cannot be used now, or None. The reference checks that can
    /// fire inside the slice, in the reference order (roster.Turn.eligible,
    /// then abilities.Turn.eligible). `manual` is true when the window's
    /// action was declared by name.
    fn eligible(&mut self, k: usize, name: &str, window: &str, manual: bool) -> R<Option<String>> {
        let j = match self.other(k) {
            Some(j) if self.present(k) && self.present(j) => j,
            _ => return Ok(Some("no perceived target".into())),
        };
        if k == j {
            return Ok(Some("requires opponent".into()));
        }
        let rule = self.rule(k, name).clone();
        let effects = rule["effects"].as_array().cloned().unwrap_or_default();
        let dist = self.dist(k, j);
        let range = |e: &Value| e.get("max_range").and_then(Value::as_f64);
        for e in &effects {
            match e["op"].as_str() {
                Some("energy") if range(e).is_some_and(|r| dist > r) => {
                    return Ok(Some("spell range or blocked path".into()));
                }
                // No sheet reach or ability ranges in the slice: 5 ft unless
                // the profile names its own range.
                Some("profile") if dist > range(e).unwrap_or(5.0) => {
                    return Ok(Some("profile range".into()));
                }
                _ => {}
            }
        }
        if self.disabled(k) || self.done() {
            return Ok(Some(
                if self.nb(k, "incapacitated") { "critical turn suppression" } else { "encounter ended" }.into(),
            ));
        }
        if effects.iter().any(|e| range(e).is_some_and(|r| dist > r)) {
            return Ok(Some("range".into()));
        }
        if let Some(cost) = rule.get("cost").and_then(Value::as_object).filter(|c| !c.is_empty()) {
            let pools: Vec<Value> = cost
                .iter()
                .map(|(p, n)| json!([self.s["units"][k]["left"][p.as_str()], n]))
                .collect();
            let blocker = self.op(
                "ability_availability",
                json!({"spent": false, "cooldown_until": 0, "turns": self.s["units"][k]["turns"],
                       "pools": pools, "reactions": self.s["units"][k]["reactions"],
                       "required_reactions": null}),
            )?;
            if let Some(why) = blocker.as_str() {
                return Ok(Some(why.into()));
            }
        }
        if rule.get("manual") == Some(&json!(true)) && !manual {
            return Ok(Some("manual only".into()));
        }
        let blocker = self.op(
            "action_window",
            json!({
                "window": window,
                "free": false,
                "own_turn": k == self.i,
                "swift": self.swift,
                "swift_debt": self.s["units"][k]["swift_debt"],
                "reactions": self.s["units"][k]["reactions"],
            }),
        )?;
        Ok(blocker.as_str().map(String::from))
    }

    /// abilities.Turn.fire for one window.
    fn fire(&mut self, k: usize, window: &str, chosen: Option<Value>) -> R<bool> {
        let mut entries = Vec::new();
        for name in self.policy(k) {
            if self.rule(k, &name)["time"] != json!(window) {
                continue;
            }
            let reason = self.eligible(k, &name, window, chosen.is_some())?;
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
        if self.trace && (!legal.is_empty() || out["rejected"].as_object().is_some_and(|r| !r.is_empty())) {
            let preferred = match &chosen {
                Some(c) => c.clone(),
                None => legal.first().map_or(Value::Null, |n| json!(n)),
            };
            self.event(json!({
                "decision": window,
                "actor": k,
                "legal": legal,
                "rejected": out["rejected"],
                "reasons": {},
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
            None => legal,
        };
        if window == "hurt" && chosen.is_none() {
            let pairs: Vec<Value> = choices.iter().map(|n| json!([n, false])).collect();
            self.op("hurt_split", json!({ "choices": pairs }))?;
            if !choices.is_empty() {
                return unsupported("hurt reaction");
            }
            return Ok(false);
        }
        let Some(name) = choices.first().cloned() else {
            return Ok(false);
        };
        if self.depth >= 12 {
            return reject("cyclic reaction chain");
        }
        if window != "main" {
            return unsupported(format!("{window} ability"));
        }
        // A rule the kernel checks but does not resolve stops here, before
        // the provoked attack or any other die.
        if let Some(why) = self.deferred[k].get(&name).cloned() {
            return unsupported(why);
        }
        if !self.before_action(k, window, &name)? {
            return Ok(false);
        }
        let cost = self.rule(k, &name).get("cost").cloned().unwrap_or(json!({}));
        self.pay(k, &cost)?;
        self.event(json!({"actor": k, "ability": name, "time": window, "cost": cost}));
        self.depth += 1;
        let effects = self.rule(k, &name)["effects"].as_array().cloned().unwrap_or_default();
        for e in effects {
            if self.done() || self.disabled(k) {
                break;
            }
            if e["op"] == json!("energy") {
                self.energy(k, &e)?;
            } else {
                self.effect(k, &e)?;
            }
        }
        self.depth -= 1;
        Ok(true)
    }

    /// roster.Turn.before_action without Ready timelines: a provoking action
    /// draws the attacks of opportunity it provokes, then one Concentration
    /// check per damaging attack. False cancels the action.
    fn before_action(&mut self, i: usize, w: &str, name: &str) -> R<bool> {
        if i != self.i || !matches!(w, "main" | "swift" | "move") {
            return Ok(true);
        }
        let Some(reason) = self.rule(i, name).get("provokes").and_then(Value::as_str).map(String::from) else {
            return Ok(true);
        };
        // roster.Turn.provoke_action
        let damage = self.provoke_threats(i, &reason)?;
        let active = self.present(i) && !self.disabled(i) && !self.done();
        if !active {
            // Nothing is spent: the slot is kept.
            self.event(json!({"cancelled": name, "actor": i, "reason": "opportunity"}));
            return Ok(false);
        }
        for amount in damage {
            if !self.concentration_check(i, name, amount)? {
                return Ok(false);
            }
        }
        Ok(true)
    }

    /// roster.Turn.provoke_threats from the mover's own square: one attack of
    /// opportunity per threatening enemy, in turn order. Returns the damage
    /// each attack dealt.
    fn provoke_threats(&mut self, mover: usize, reason: &str) -> R<Vec<i64>> {
        let mut damage = Vec::new();
        let origin = self.s["actors"][mover]["position"].clone();
        for attacker in self.enemies(mover) {
            if !self.present(attacker) || self.dist(attacker, mover) > 5.0 + 1e-9 {
                continue;
            }
            let Some(rule) = self.s["actors"][attacker].get("opportunity").and_then(Value::as_str).map(String::from)
            else {
                continue;
            };
            if !self.sees(attacker, mover) {
                continue;
            }
            let unit = &self.s["units"][attacker];
            let source = unit.get("opportunity_source").cloned().unwrap_or(Value::Null);
            if unit.get("flat_footed") == Some(&json!(true)) && source.is_null() {
                continue;
            }
            let left = unit["opportunity_left"].as_i64().unwrap_or(0);
            if left == 0 || self.disabled(attacker) {
                continue;
            }
            // Mobility's +4 dodge against the attack is not ported.
            let mobility = self.s["sheets"][mover]
                .get("feat_checks")
                .and_then(Value::as_array)
                .is_some_and(|rows| {
                    rows.iter().any(|r| {
                        r["name"].as_str().is_some_and(|n| n.to_lowercase() == "mobility") && r["status"] == json!("pass")
                    })
                });
            if mobility {
                return unsupported("Mobility against an attack of opportunity");
            }
            self.s["units"][attacker]["opportunity_left"] = json!(left - 1);
            let prior = self.target;
            let (hp, nonlethal) = (self.ni(mover, "hp"), self.ni(mover, "nonlethal"));
            self.bind(attacker, mover);
            self.event(json!({
                "actor": attacker,
                "opportunity_attack": rule,
                "provoked_by": self.ids[mover],
                "provoked_by_action": reason,
                "origin": origin,
                "action_source": ACTION_SOURCE,
                "remaining": left - 1,
                "source": source,
            }));
            let attack = self.rule(attacker, &rule)["effects"][0].clone();
            let struck = self.profile(attacker, &attack);
            self.target = prior;
            struck?;
            let taken = hp - self.ni(mover, "hp") + self.ni(mover, "nonlethal") - nonlethal;
            if taken > 0 {
                damage.push(taken);
            }
            if !self.present(mover) || self.disabled(mover) || self.done() {
                return Ok(damage);
            }
        }
        Ok(damage)
    }

    /// roster.Turn.concentration_check: DC 10 + damage + spell level. A
    /// failure loses the spell and its cost.
    fn concentration_check(&mut self, i: usize, name: &str, damage: i64) -> R<bool> {
        let spell = self.s["actors"][i]["spells"][name].clone();
        if !spell.is_object() {
            return Ok(true);
        }
        let dc = 10 + damage + spell["level"].as_i64().unwrap_or(0);
        let raw = self.die(20)?;
        let total = raw + spell["concentration"].as_i64().unwrap_or(0);
        self.event(json!({"actor": i, "concentration": total, "dc": dc, "interrupted": name}));
        let kept = self.op("d20_check", json!({"raw": raw, "total": total, "target": dc, "natural": false}))?;
        if kept == json!(true) {
            return Ok(true);
        }
        let cost = self.rule(i, name).get("cost").cloned().unwrap_or(json!({}));
        self.pay(i, &cost)?;
        self.event(json!({"actor": i, "cancelled": name, "reason": "concentration"}));
        Ok(false)
    }

    fn full_effect(&mut self) -> R<()> {
        let outcome = self.op(
            "save_outcome",
            json!({"saved": false, "half": false, "evasion_window": false, "evasion": false, "improved": false}),
        )?;
        if outcome != json!("full") {
            return unsupported("save outcome");
        }
        Ok(())
    }

    /// abilities.Turn.effect for a single-target energy effect: spell
    /// resistance once, then each packet.
    fn energy(&mut self, i: usize, e: &Value) -> R<()> {
        let Some(j) = self.other(i) else {
            return unsupported("energy without a target");
        };
        if e.get("sr") == Some(&json!(true)) {
            let x = self.die(20)?;
            let sr = self.s["sheets"][j]["card"].get("sr").cloned().unwrap_or(json!(0));
            let cl = e["cl"].as_i64().unwrap_or(0);
            self.event(json!({"sr": sr, "roll": x, "cl": e["cl"]}));
            let pierced = self.op(
                "d20_check",
                json!({"raw": x, "total": x + cl, "target": sr, "natural": false}),
            )?;
            if pierced != json!(true) {
                return Ok(());
            }
        }
        self.full_effect()?;
        match e.get("packets").and_then(Value::as_i64) {
            Some(n) => {
                for _ in 0..n {
                    self.full_effect()?;
                    self.energy_packet(i, j, e)?;
                }
            }
            None => self.energy_packet(i, j, e)?,
        }
        Ok(())
    }

    /// One energy packet: roll, typed damage, HP, score and its event.
    fn energy_packet(&mut self, i: usize, j: usize, e: &Value) -> R<()> {
        let rolled = match e.get("value") {
            Some(Value::String(expr)) => {
                let (count, sides, modifier) = parse_dice(expr).unwrap_or((0, 1, 0));
                let mut total = modifier;
                for _ in 0..count {
                    total += self.die(sides)?;
                }
                total
            }
            Some(v) => v.as_i64().unwrap_or(0),
            None => 0,
        };
        let value = self.op("halve", json!({"value": rolled, "halve": false}))?;
        let value = self.op("typed_damage", json!({"raw": value, "resistance": 0, "immune": false}))?;
        let v = value.as_i64().unwrap_or(0);
        let hp = self.op("damage", json!({"hp": self.ni(j, "hp"), "amount": v}))?;
        self.set_nat(j, "hp", hp.clone());
        if v != 0 && j != i {
            let score = self.s["score"][i].as_i64().unwrap_or(0);
            self.s["score"][i] = json!(score + 1);
        }
        if hp.as_i64().unwrap_or(0) <= 0 && !self.nb(j, "critical_immune") {
            // The energy critical, survival and lethal triggers (Death Throes)
            // are not ported.
            return unsupported("energy drop to zero HP");
        }
        self.event(json!({"actor": i, "target": j, "effect": "energy", "value": v}));
        Ok(())
    }

    /// abilities.Turn.effect for a profile: no save, no value, then the strike.
    fn effect(&mut self, k: usize, e: &Value) -> R<()> {
        self.op(
            "save_outcome",
            json!({"saved": false, "half": false, "evasion_window": false, "evasion": false, "improved": false}),
        )?;
        let value = self.op("halve", json!({"value": 0, "halve": false}))?;
        self.profile(k, e)?;
        self.event(json!({"actor": k, "target": k, "effect": "profile", "value": value}));
        Ok(())
    }

    /// abilities.Turn.profile for one ordinary melee swing, with
    /// fused_round.resolve_strike inside it.
    fn profile(&mut self, i: usize, e: &Value) -> R<()> {
        let Some(j) = self.other(i) else {
            return unsupported("profile without a target");
        };
        if self.done() || self.disabled(i) || !self.present(j) {
            return Ok(());
        }
        let accuracy = e["accuracy"].as_i64().unwrap_or(0);
        let (count, sides, dice_mod) = parse_dice(e["dice"].as_str().unwrap_or("")).unwrap_or((0, 1, 0));
        let weapon_bonus = e.get("bonus").and_then(Value::as_i64).unwrap_or(0);
        let threat = e.get("critical").and_then(Value::as_i64).unwrap_or(20);
        let crit_mult = e.get("multiplier").and_then(Value::as_i64).unwrap_or(2);
        let ac = self.ni(j, "ac");
        let to_hit = accuracy;

        let mut x = Map::new();
        x.insert("attacker".into(), json!(self.name(i)));
        x.insert("target".into(), json!(self.name(j)));
        x.insert("label".into(), json!(""));
        let raw = self.die(20)?;
        x.insert("initial_d20".into(), json!(raw));
        if raw + to_hit >= ac {
            // The defender's "before" window (no reaction rules in the slice).
            self.fire(j, "before", None)?;
        }
        let roll = self.op(
            "attack_roll",
            json!({"raw": raw, "modifier": to_hit, "ac": ac, "threat_range": threat,
                   "critical_immune": self.nb(j, "critical_immune"), "natural": false}),
        )?;
        let hit = roll["hit"].as_bool().unwrap_or(false);
        let threatened = roll["threatened"].as_bool().unwrap_or(false);
        let (mut confirmed, mut confirm_raw, mut confirm_total) = (false, Value::Null, Value::Null);
        if threatened && hit {
            let c = self.die(20)?;
            let total = c + to_hit;
            confirmed = self
                .op("d20_check", json!({"raw": c, "total": total, "target": ac, "natural": false}))?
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
            ("deceptive_spend", json!(0)),
            ("deceptive_bonus_vs_defense", json!(0)),
            ("targeted", Value::Null),
            ("threatened", json!(threatened)),
            ("confirm_modifier", json!(to_hit)),
            ("confirm_raw", confirm_raw),
            ("confirm_total", confirm_total),
            ("confirmed_crit", json!(confirmed)),
        ] {
            x.insert(k.into(), v);
        }
        let mut method: Option<&str> = None;
        let mut options = Value::Null;
        let mut defended = false;
        let mut fury_damage = 0;
        if !hit {
            x.insert("result".into(), json!("MISS (chassis)"));
            x.insert("damage_dealt".into(), json!(0));
        } else {
            let gate = self.op(
                "gate",
                json!({"confirmed": confirmed, "suppressed": self.nb(j, "incapacitated"),
                       "all_out": self.nb(j, "all_out")}),
            )?;
            let (mut rolled, mut total, mut rolls, mut target) = (false, Value::Null, Value::Null, Value::Null);
            let note = match gate.as_str() {
                Some("critical") => "Confirmed crit — undefendable, no 3d6 rolled.".to_string(),
                Some("suppressed") => "Critical suppression through the next affected own turn.".to_string(),
                Some("all_out") => format!("{} is All-Out this round — no active defenses.", self.name(j)),
                _ => {
                    // The sheet has no Dodge, so the best Parry defends; each
                    // parry this round counts against the next.
                    let prior = self.s["units"][j]["parries"].as_i64().unwrap_or(0);
                    let best = self.ni(j, "defense_value");
                    self.s["units"][j]["parries"] = json!(prior + 1);
                    method = Some("Parry");
                    options = json!({"dodge": "unresolved", "parry": best, "prior_parries": prior});
                    let t = self.op(
                        "target",
                        json!({"rating": best, "penalty": 0, "threats": self.ni(j, "multi_threat_count")}),
                    )?;
                    let faces = [self.die(6)?, self.die(6)?, self.die(6)?];
                    let sum: i64 = faces.iter().sum();
                    let contest = self.op(
                        "contest",
                        json!({"target": t, "total": sum, "halve": false, "limits": false}),
                    )?;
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
            } else {
                let mut dmg_rolls = Vec::new();
                for _ in 0..count {
                    dmg_rolls.push(self.die(sides)?);
                }
                let raw_damage = dmg_rolls.iter().sum::<i64>() + dice_mod + weapon_bonus;
                let (multiplier, source) = if confirmed {
                    (crit_mult, json!(format!("confirmed crit x{crit_mult}")))
                } else {
                    (1, Value::Null)
                };
                let armor = self.op(
                    "armor_damage",
                    json!({"raw": raw_damage, "dr": self.ni(j, "dr"), "ignores_armor": false, "multiplier": multiplier}),
                )?;
                let packet = armor["final"].as_i64().unwrap_or(0);
                let after = self.op(
                    "injury_packet",
                    json!({"hp": self.ni(j, "hp"), "nonlethal": 0, "lethal_damage": packet, "nonlethal_damage": 0}),
                )?;
                self.set_nat(j, "hp", after[0].clone());
                self.set_nat(j, "nonlethal", after[1].clone());
                let hp = self.ni(j, "hp");
                for (k, v) in [
                    ("dmg_rolls", json!(dmg_rolls)),
                    ("dmg_mod", json!(dice_mod)),
                    ("mighty_blow_applied", json!(false)),
                    ("raw_damage_before_dr", json!(raw_damage)),
                    ("dr_applied", armor["dr_applied"].clone()),
                    ("damage_after_dr", armor["after_dr"].clone()),
                    ("multiplier", json!(multiplier)),
                    ("multiplier_source", source),
                    ("damage_dealt", json!(packet)),
                    ("target_hp_after", json!(hp)),
                ] {
                    x.insert(k.into(), v);
                }
                if (confirmed || hp <= 0) && !self.nb(j, "critical_immune") {
                    let table = self.critical_table(j, packet)?;
                    x.insert("crit_table".into(), table);
                }
                if !dmg_rolls.is_empty() && dmg_rolls.iter().all(|&r| r == sides) {
                    let bonus = self.die(sides)?;
                    let left = self.op("damage", json!({"hp": self.ni(j, "hp"), "amount": bonus}))?;
                    self.set_nat(j, "hp", left.clone());
                    fury_damage = bonus;
                    x.insert(
                        "fury".into(),
                        json!({"trigger_rule": "all base dice maxed", "bonus_roll": bonus,
                               "bonus_damage": bonus, "target_hp_after_fury": left}),
                    );
                }
                x.insert("result".into(), json!("HIT — damage dealt"));
            }
        }
        // Back in profile: name the defense that was rolled.
        if let (Some(m), true) = (method, x.get("defense_rolled") == Some(&json!(true))) {
            if self.trace {
                x.insert("defense_options".into(), options);
            }
            x.insert("active_defense".into(), json!(m));
            let note = x["defense_note"].as_str().unwrap_or("").to_string();
            let rest = note.split_once(' ').map_or("", |(_, r)| r);
            x.insert("defense_note".into(), json!(format!("{m} {rest}")));
        }
        // survive(j): no survival pool or lethal trigger in the slice.
        self.event(Value::Object(x.clone()));
        let dealt = x["damage_dealt"].as_i64().unwrap_or(0);
        if dealt + fury_damage > 0 {
            let score = self.s["score"][i].as_i64().unwrap_or(0);
            self.s["score"][i] = json!(score + 1);
            if self.ni(j, "hp") <= 0 && !self.done() {
                return unsupported("cleave after a drop");
            }
            if self.done() {
                return Ok(());
            }
            self.fire(j, "hurt", None)?;
        } else if !hit {
            self.fire(j, "miss", None)?;
        }
        Ok(())
    }

    /// Location, severity and consequence, applied to the defender.
    fn critical_table(&mut self, j: usize, packet: i64) -> R<Value> {
        let mut faces = Vec::new();
        let location = loop {
            let face = self.die(10)?;
            faces.push(face);
            let found = self.op(
                "location",
                json!({"face": face, "no_head": self.nb(j, "no_head"), "no_neck": self.nb(j, "no_neck")}),
            )?;
            if let Some(l) = found.as_str() {
                break l.to_string();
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
