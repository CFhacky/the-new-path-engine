//! `new-path-fight`: a named fight with no Python at run time.
//!
//!     new-path-fight [--fighters DIR] A B [vs ...] --seed N [--count K]
//!
//! The port of `fight.py`'s default path: `build` (labels, teams, positions,
//! the missing-Dodge rule, ratified lethal bindings, summoned creatures),
//! native encounter start (`start.rs`), the pit's adaptive policy settings,
//! the `approach` planner, kernel turns with event capture (`turn.rs`), and
//! `combat_log`'s changes / visible / merge / actions / line rendering. The
//! output is `python fight.py A B --seed N` byte for byte.
//!
//! The fighters come from files `python fight.py --export-fighters DIR`
//! writes (one per name in `python fight.py --list`). Left to Python: names
//! with `+` or `@`, sheet `.json` paths, the scripted Arik against Rilvyr
//! pit, `--markdown`, and any fight the kernel refuses (fight.py runs those
//! on its Python reference; this command says so and stops).

use new_path_kernel::start::{self, J};
use new_path_kernel::turn;
use serde::Deserialize;
use serde_json::{json, Map, Value};
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::path::{Path, PathBuf};
use std::rc::Rc;

const FORMAT: &str = "new-path-fighter/1";
const CAMPAIGN: [&str; 2] = ["arik", "rilvyr"];
const RULING: &str = "needs an owner ruling";
/// combat_log.record's turn limit.
const LIMIT: usize = 200;

// ------------------------------------------------------------ fighter files

struct Fighter {
    /// What building the sheet prints in fight.py (the 5e Codex fixture line).
    printed: String,
    report: J,
    actor: J,
    notes: Vec<(String, Vec<String>)>,
    no_dodge: bool,
    bindings: J,
    /// (creatures its summoning spells bring, its report as the summoner).
    summons: Option<(Vec<String>, J)>,
    summons_error: Option<String>,
}

fn read_json(path: &Path) -> Result<J, String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let mut de = serde_json::Deserializer::from_str(&text);
    let v = J::deserialize(&mut de).map_err(|e| format!("{}: {e}", path.display()))?;
    de.end().map_err(|e| format!("{}: {e}", path.display()))?;
    Ok(v)
}

fn python_only(name: &str) -> Option<&'static str> {
    if name.ends_with(".json") {
        Some("a sheet .json path")
    } else if name.contains('+') {
        Some("a name with + (an added spell, power, maneuver or feat)")
    } else if name.contains('@') {
        Some("a name with @ (named summons)")
    } else {
        None
    }
}

fn load(dir: &Path, name: &str) -> Result<Fighter, String> {
    if let Some(what) = python_only(name) {
        return Err(format!(
            "{name}: {what} is not exported for the Rust fight command; run python fight.py with the same names"
        ));
    }
    let plain = !name.is_empty()
        && name.chars().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || "._-".contains(c));
    let path = dir.join(format!("{name}.json"));
    if !plain || !path.is_file() {
        // The index says why a fighter was not exported.
        let why = read_json(&dir.join("index.json"))
            .ok()
            .and_then(|index| index.get("failed").and_then(|f| f.get(name)).and_then(J::as_str).map(String::from));
        return Err(match why {
            Some(why) => format!("{name} was not exported: {why}"),
            None if dir.join("index.json").is_file() => format!(
                "unknown fighter {name:?}: no {} (names: python fight.py --list; names with + or @ and sheet \
                 .json paths run on python fight.py)",
                path.display()
            ),
            None => format!(
                "no fighter files in {}: write them with python fight.py --export-fighters, or name the \
                 folder with --fighters DIR",
                dir.display()
            ),
        });
    }
    let v = read_json(&path)?;
    if v.get("format").and_then(J::as_str) != Some(FORMAT) {
        return Err(format!("{}: not a {FORMAT} file; export the fighters again", path.display()));
    }
    let field = |k: &str| v.get(k).cloned().ok_or_else(|| format!("{}: no {k}", path.display()));
    let strings = |x: &J| match x {
        J::Arr(v) => v.iter().filter_map(J::as_str).map(String::from).collect::<Vec<_>>(),
        _ => Vec::new(),
    };
    let notes = match v.get("notes") {
        Some(J::Obj(m)) => m.iter().map(|(k, x)| (k.clone(), strings(x))).collect(),
        _ => Vec::new(),
    };
    let summons = match v.get("summons") {
        Some(s) => Some((
            s.get("creatures").map(strings).unwrap_or_default(),
            s.get("report").cloned().ok_or_else(|| format!("{}: summons without a report", path.display()))?,
        )),
        None => None,
    };
    Ok(Fighter {
        printed: v.get("printed").and_then(J::as_str).unwrap_or("").to_string(),
        report: field("report")?,
        actor: field("actor")?,
        notes,
        no_dodge: v.get("no_dodge").is_some_and(J::truthy),
        bindings: v.get("lethal_bindings").cloned().unwrap_or(J::Obj(Vec::new())),
        summons,
        summons_error: v.get("summons_error").and_then(J::as_str).map(String::from),
    })
}

// ------------------------------------------------------------ fight.build

fn remove(d: &mut J, k: &str) {
    if let J::Obj(m) = d {
        m.retain(|(key, _)| key != k);
    }
}

/// `d.setdefault(k, {})`.
fn mapping<'a>(d: &'a mut J, k: &str) -> &'a mut J {
    if !d.has(k) {
        d.set(k, J::Obj(Vec::new()));
    }
    match d.get_mut(k) {
        Some(x) => x,
        None => unreachable!("set above"),
    }
}

fn keys(x: Option<&J>) -> Vec<String> {
    match x {
        Some(J::Obj(m)) => m.iter().map(|(k, _)| k.clone()).collect(),
        Some(J::Arr(v)) => v.iter().filter_map(J::as_str).map(String::from).collect(),
        _ => Vec::new(),
    }
}

fn card_name(report: &J) -> Result<String, String> {
    report
        .get("card")
        .and_then(|c| c.get("name"))
        .and_then(J::as_str)
        .map(String::from)
        .ok_or_else(|| "a fighter file has no card name".to_string())
}

struct Opening {
    /// What fight.py's sheet building printed, in the order it built them.
    printed: String,
    state: J,
    skipped: Vec<String>,
    notes: BTreeMap<String, Vec<String>>,
    no_dodge: BTreeSet<String>,
}

fn refused(what: &str, why: &str) -> String {
    format!(
        "{what}: {why}. fight.py runs this fight on its Python reference; run python fight.py with the same names"
    )
}

/// fight.build: the opening state, and the effects left out for want of a ruling.
fn build(dir: &Path, side_a: &[String], side_b: &[String], seed: i64) -> Result<Opening, String> {
    let mut reports: Vec<J> = Vec::new();
    let mut people: Vec<J> = Vec::new();
    let mut ratified: Vec<J> = Vec::new();
    let mut seen: HashMap<String, usize> = HashMap::new();
    let mut notes = BTreeMap::new();
    let mut no_dodge = BTreeSet::new();
    let mut printed = String::new();
    for (team, side, x) in [("a", side_a, 0i64), ("b", side_b, 5i64)] {
        let mut row = 0i64;
        for name in side {
            let lead = load(dir, name)?;
            printed.push_str(&lead.printed);
            if let Some(why) = &lead.summons_error {
                return Err(why.clone());
            }
            let mut entries = Vec::new();
            let creatures = lead.summons.as_ref().map(|s| s.0.clone()).unwrap_or_default();
            let report = lead.summons.as_ref().map(|s| s.1.clone()).unwrap_or_else(|| lead.report.clone());
            entries.push((report, lead, false));
            for creature in &creatures {
                let f = load(dir, creature)?;
                printed.push_str(&f.printed);
                entries.push((f.report.clone(), f, true));
            }
            let mut caster = J::Null;
            for (mut report, f, summoned) in entries {
                let mut actor = f.actor;
                for (k, v) in f.notes {
                    notes.insert(k, v);
                }
                if f.no_dodge {
                    if let Some(card) = report.get_mut("card") {
                        card.set("dodge", J::int(0));
                    }
                    no_dodge.insert(card_name(&report)?);
                }
                let base = card_name(&report)?;
                let n = seen.entry(base.clone()).or_insert(0);
                *n += 1;
                let label = if *n > 1 { format!("{base} {n}") } else { base };
                actor.set("id", J::s(&label));
                actor.set("team", J::s(team));
                actor.set("position", J::Arr(vec![J::int(x), J::int(5 * row), J::int(0)]));
                remove(&mut actor, "dodge_target"); // the pit names its opponent
                if !actor.has("speed") {
                    actor.set("speed", J::int(30));
                }
                if summoned {
                    // Waits off the field until its caster's summoning brings it.
                    actor.set("summoned_by", caster.clone());
                } else {
                    caster = J::s(&label);
                }
                row += 1;
                reports.push(report);
                people.push(actor);
                ratified.push(f.bindings);
            }
        }
    }
    let triggers =
        |report: &J| keys(report.get("card").and_then(|c| c.get("lethal_triggers")));
    let mut skipped = Vec::new();
    for ((report, actor), ratified) in reports.iter().zip(people.iter_mut()).zip(&ratified) {
        mapping(actor, "lethal_bindings");
        mapping(actor, "omitted_lethal_triggers");
        let id = actor.get("id").and_then(J::as_str).unwrap_or("").to_string();
        for trigger in triggers(report) {
            let held = |k: &str| actor.get(k).is_some_and(|m| m.has(&trigger));
            if held("lethal_bindings") || held("omitted_lethal_triggers") {
                continue;
            }
            if let Some(binding) = ratified.get(&trigger) {
                mapping(actor, "lethal_bindings").set(&trigger, binding.clone());
            } else {
                mapping(actor, "omitted_lethal_triggers").set(&trigger, J::s(RULING));
                skipped.push(format!("{id}: {trigger}"));
            }
        }
    }
    loop {
        let request = J::Obj(vec![
            ("reports".into(), J::Arr(reports.clone())),
            ("actors".into(), J::Arr(people.clone())),
            ("seed".into(), J::int(seed)),
            ("scoped".into(), J::Bool(true)),
        ]);
        match start::create(&request) {
            Ok(mut state) => {
                // The pit's adaptive policy (revision 2) for every fighter.
                state.set("adaptive", J::Bool(true));
                state.set("tactics_revision", J::int(2));
                return Ok(Opening { printed, state, skipped, notes, no_dodge });
            }
            Err(start::Stop::Unsupported(why)) => return Err(refused("the native encounter start does not cover this roster", &why)),
            Err(start::Stop::Error(message)) => {
                let Some(list) = unresolved(&message) else {
                    return Err(format!("the encounter cannot start: {message}"));
                };
                for trigger in list.split(", ") {
                    for (i, report) in reports.iter().enumerate() {
                        if triggers(report).iter().any(|t| t == trigger) {
                            mapping(&mut people[i], "omitted_lethal_triggers").set(trigger, J::s(RULING));
                            let id = people[i].get("id").and_then(J::as_str).unwrap_or("");
                            skipped.push(format!("{id}: {trigger}"));
                        }
                    }
                }
            }
        }
    }
}

/// fight.UNRESOLVED: `lethal trigger requires (?:spatial )?scene binding: (.+)`.
fn unresolved(message: &str) -> Option<&str> {
    for head in ["lethal trigger requires spatial scene binding: ", "lethal trigger requires scene binding: "] {
        if let Some(at) = message.find(head) {
            let rest = &message[at + head.len()..];
            let rest = rest.split('\n').next().unwrap_or(rest);
            if !rest.is_empty() {
                return Some(rest);
            }
        }
    }
    None
}

fn to_value(x: &J) -> Value {
    match x {
        J::Null => Value::Null,
        J::Bool(b) => Value::Bool(*b),
        J::Num(n) => Value::Number(n.clone()),
        J::Str(s) => Value::String(s.clone()),
        J::Arr(v) => Value::Array(v.iter().map(to_value).collect()),
        J::Obj(m) => Value::Object(m.iter().map(|(k, v)| (k.clone(), to_value(v))).collect()),
    }
}

/// kernel_bridge._key_order: the mapping orders roster reads and the
/// kernel's sorted maps lose.
fn key_order(state: &J) -> Value {
    let mut order = Map::new();
    let list = |x: Option<&J>| match x {
        Some(J::Arr(v)) => v.clone(),
        _ => Vec::new(),
    };
    let (actors, sheets) = (list(state.get("actors")), list(state.get("sheets")));
    let names = |x: Option<&J>| match x {
        Some(J::Obj(m)) => m.iter().map(|(k, _)| k.clone()).collect::<Vec<_>>(),
        _ => Vec::new(),
    };
    let mut senses = Vec::new();
    let mut found = false;
    for (actor, sheet) in actors.iter().zip(&sheets) {
        let mut mine = names(sheet.get("card").and_then(|c| c.get("senses")));
        for k in names(actor.get("senses")) {
            if !mine.contains(&k) {
                mine.push(k);
            }
        }
        found = found || !mine.is_empty();
        senses.push(mine);
    }
    if found {
        order.insert("senses".into(), json!(senses));
    }
    if let Some(J::Obj(summons)) = state.get("summons") {
        order.insert("summons".into(), json!(summons.iter().map(|(k, _)| k).collect::<Vec<_>>()));
        if sheets.iter().all(|x| matches!(x.get("rules"), Some(J::Obj(_)))) {
            let rules: Vec<Vec<String>> = sheets
                .iter()
                .map(|x| match x.get("rules") {
                    Some(J::Obj(rules)) => rules
                        .iter()
                        .filter(|(_, rule)| match rule.get("effects") {
                            Some(J::Arr(effects)) => {
                                effects.iter().any(|e| e.get("op").is_some_and(|op| op.as_str() == Some("summon")))
                            }
                            _ => false,
                        })
                        .map(|(name, _)| name.clone())
                        .collect(),
                    _ => Vec::new(),
                })
                .collect();
            order.insert("summon_rules".into(), json!(rules));
        }
    }
    if order.is_empty() {
        Value::Null
    } else {
        Value::Object(order)
    }
}

// ------------------------------------------------------------ fight.approach

fn position(actor: &Value) -> [f64; 3] {
    let mut p = [0.0; 3];
    for (k, x) in actor["position"].as_array().into_iter().flatten().take(3).enumerate() {
        p[k] = x.as_f64().unwrap_or(0.0);
    }
    p
}

/// Each sheet's own policy, after stepping toward the nearest enemy it can see.
fn approach(state: &Value, sheets: &Rc<Value>, order: &Value) -> Result<Vec<Map<String, Value>>, String> {
    let view = match turn::outlook(state.clone(), Rc::clone(sheets), order.clone()) {
        Ok(view) => view,
        Err(turn::Stop::Unsupported(why)) => return Err(refused("the kernel refused this fight", &why)),
        Err(turn::Stop::Rejected(why)) => return Err(format!("the state cannot take a turn: {why}")),
    };
    let wait = vec![Map::new()];
    if !view.present {
        return Ok(wait); // a creature waiting to be summoned has no turn yet
    }
    let people = &state["actors"];
    let i = view.actor;
    let here = position(&people[i]);
    let mut standing: Vec<usize> = view.enemies.iter().filter(|(_, disabled)| !disabled).map(|(j, _)| *j).collect();
    if standing.is_empty() {
        standing = view.enemies.iter().map(|(j, _)| *j).collect();
    }
    let Some(&first) = standing.first() else {
        return Ok(wait);
    };
    let mut j = first;
    for &k in &standing[1..] {
        if turn::distance(here, position(&people[k])) < turn::distance(here, position(&people[j])) {
            j = k;
        }
    }
    let there = position(&people[j]);
    let reach = people[i].get("reach").and_then(Value::as_f64).unwrap_or(5.0);
    let mut target = Map::new();
    target.insert("target".into(), people[j]["id"].clone());
    let gap = turn::distance(here, there);
    if gap <= reach + 1e-3 {
        return Ok(vec![target, Map::new()]);
    }
    // Stop a hair inside reach so rounding never leaves the fighter short.
    let speed = people[i].get("speed").and_then(Value::as_f64).unwrap_or(30.0);
    let near = gap - reach + 0.01;
    let travel = if speed < near { speed } else { near };
    let dest: Vec<Value> =
        (0..3).map(|c| json!(turn::round3(here[c] + (there[c] - here[c]) * travel / gap))).collect();
    let mut advance = Map::new();
    advance.insert("move".into(), Value::Array(dest));
    let mut strike = target;
    strike.extend(advance.clone());
    Ok(vec![strike, advance, Map::new()])
}

// ------------------------------------------------------------ Python text

fn py_str(v: &Value) -> String {
    match v {
        Value::String(s) => s.clone(),
        _ => turn::python_repr(v),
    }
}

fn truthy(v: Option<&Value>) -> bool {
    match v {
        None | Some(Value::Null) => false,
        Some(Value::Bool(b)) => *b,
        Some(Value::Number(n)) => n.as_f64().is_some_and(|f| f != 0.0),
        Some(Value::String(s)) => !s.is_empty(),
        Some(Value::Array(a)) => !a.is_empty(),
        Some(Value::Object(m)) => !m.is_empty(),
    }
}

fn whole(v: &Value) -> Option<i128> {
    match v {
        Value::Number(n) if !n.is_f64() => n.as_i64().map(i128::from).or_else(|| n.as_u64().map(i128::from)),
        _ => None,
    }
}

/// `str(e.get(k))`.
fn text(e: &Value, k: &str) -> String {
    py_str(e.get(k).unwrap_or(&Value::Null))
}

/// `f"{x:+d}"`.
fn signed(v: &Value) -> String {
    match whole(v) {
        Some(n) => format!("{n:+}"),
        None => {
            let f = v.as_f64().unwrap_or(0.0);
            format!("{}{}", if f >= 0.0 { "+" } else { "" }, py_str(v))
        }
    }
}

/// `a + b` of two JSON numbers.
fn add(a: &Value, b: &Value) -> Value {
    match (whole(a), whole(b)) {
        (Some(x), Some(y)) => json!((x + y) as i64),
        _ => json!(a.as_f64().unwrap_or(0.0) + b.as_f64().unwrap_or(0.0)),
    }
}

fn at_least(a: &Value, b: &Value) -> bool {
    match (whole(a), whole(b)) {
        (Some(x), Some(y)) => x >= y,
        _ => a.as_f64().unwrap_or(f64::NAN) >= b.as_f64().unwrap_or(f64::NAN),
    }
}

/// A mapping's keys as kernel_bridge._like orders them: the template's
/// first, then the rest as the kernel wrote them.
fn like<'a>(m: &'a Map<String, Value>, template: &[&str]) -> Vec<&'a String> {
    let mut out: Vec<&String> = Vec::new();
    for t in template {
        if let Some((k, _)) = m.get_key_value(*t) {
            out.push(k);
        }
    }
    for k in m.keys() {
        if !template.contains(&k.as_str()) {
            out.push(k);
        }
    }
    out
}

const READY: [&str; 4] = ["against", "when", "action", "within"];
const SPELL: [&str; 5] = ["actor", "spell", "roll", "cl", "sr"];
const DEFENSE: [&str; 4] = ["dodge", "parry", "prior_parries", "dodge_basis"];
const ZONE: [&str; 13] =
    ["min", "max", "tags", "start", "end", "radius", "owner", "effects", "pulse", "enter", "drift", "away", "seek"];

/// The key order kernel_bridge._events_like gives one field of an event.
fn template(key: &str, v: &Value) -> &'static [&'static str] {
    match key {
        "ready" => &READY,
        "created" => &ZONE,
        "defense_options" if v.get("dodge_basis").is_some() => &DEFENSE,
        _ => &[],
    }
}

/// `str` of an event field, its mapping in the reference's key order.
fn field_text(key: &str, v: &Value) -> String {
    match v {
        Value::Object(m) => {
            let parts: Vec<String> = like(m, template(key, v))
                .into_iter()
                .map(|k| format!("{}: {}", turn::python_repr(&json!(k)), turn::python_repr(&m[k])))
                .collect();
            format!("{{{}}}", parts.join(", "))
        }
        _ => py_str(v),
    }
}

/// `json.dumps(v, ensure_ascii=False)`, a mapping at the top in `order`.
fn dumps(v: &Value, order: &[&str]) -> String {
    match v {
        Value::Null => "null".into(),
        Value::Bool(b) => b.to_string(),
        Value::Number(n) if n.is_f64() => turn::python_repr(v),
        Value::Number(n) => n.to_string(),
        Value::String(s) => serde_json::to_string(s).unwrap_or_default(),
        Value::Array(a) => format!("[{}]", a.iter().map(|x| dumps(x, &[])).collect::<Vec<_>>().join(", ")),
        Value::Object(m) => {
            let parts: Vec<String> = like(m, order)
                .into_iter()
                .map(|k| format!("{}: {}", serde_json::to_string(k).unwrap_or_default(), dumps(&m[k], &[])))
                .collect();
            format!("{{{}}}", parts.join(", "))
        }
    }
}

// ------------------------------------------------------------ combat_log.changes

/// Keys of a checkpoint state that are bookkeeping, not table state.
const QUIET: [&str; 7] = ["cursor", "seed", "trace_choices", "adaptive", "tactics_revision", "caution", "index"];
/// Turn bookkeeping kept in the trace but left out of the readable log.
const BOOKKEEPING: [&str; 7] =
    ["own_turn_active", "own_turns_completed", "turns", "pressure", "saw_idle", "incoming", "committed"];

#[derive(Clone, PartialEq, Eq, Hash)]
enum Seg {
    K(String),
    I(usize),
}

enum Leaf<'a> {
    V(&'a Value),
    T(String),
}

/// Python's `==` on JSON values.
fn py_eq(a: &Value, b: &Value) -> bool {
    let number = |v: &Value| match v {
        Value::Bool(b) => Some(json!(*b as i64)),
        Value::Number(_) => Some(v.clone()),
        _ => None,
    };
    match (a, b) {
        (Value::Array(x), Value::Array(y)) => x.len() == y.len() && x.iter().zip(y).all(|(p, q)| py_eq(p, q)),
        (Value::Object(x), Value::Object(y)) => {
            x.len() == y.len() && x.iter().all(|(k, p)| y.get(k).is_some_and(|q| py_eq(p, q)))
        }
        (Value::String(x), Value::String(y)) => x == y,
        (Value::Null, Value::Null) => true,
        _ => match (number(a), number(b)) {
            (Some(x), Some(y)) => match (whole(&x), whole(&y)) {
                (Some(p), Some(q)) => p == q,
                _ => x.as_f64() == y.as_f64(),
            },
            _ => false,
        },
    }
}

fn leaf_eq(a: &Leaf, b: &Leaf) -> bool {
    match (a, b) {
        (Leaf::V(x), Leaf::V(y)) => py_eq(x, y),
        (Leaf::T(x), Leaf::T(y)) => x == y,
        (Leaf::T(x), Leaf::V(Value::String(y))) | (Leaf::V(Value::String(y)), Leaf::T(x)) => x == y,
        _ => false,
    }
}

/// combat_log.mod_text.
fn mod_text(m: &Map<String, Value>) -> String {
    let stat = py_str(m.get("stat").unwrap_or(&Value::Null));
    let value = m.get("value").unwrap_or(&Value::Null);
    let mut out = match whole(value) {
        Some(n) => format!("{stat} {n:+}"),
        None => format!("{stat} {}", py_str(value)),
    };
    for (k, v) in m {
        if !matches!(k.as_str(), "group" | "stat" | "value") {
            out.push_str(&format!(" {k}={}", py_str(v)));
        }
    }
    out
}

/// combat_log.flatten: leaf paths of a checkpoint state. Scalar lists stay whole.
fn flatten<'a>(v: &'a Value, path: &mut Vec<Seg>, out: &mut HashMap<Vec<Seg>, Leaf<'a>>) {
    match v {
        Value::Object(m) => {
            for (k, x) in m {
                path.push(Seg::K(k.clone()));
                flatten(x, path, out);
                path.pop();
            }
        }
        Value::Array(a) if a.iter().any(|x| x.is_object() || x.is_array()) => {
            if a.iter().all(|x| x.get("group").is_some()) {
                // Modifier lists: one leaf per entry, keyed by group, not position.
                let mut seen: Vec<(&Value, usize)> = Vec::new();
                for x in a {
                    let group = &x["group"];
                    let n = match seen.iter_mut().find(|(g, _)| py_eq(g, group)) {
                        Some(slot) => {
                            slot.1 += 1;
                            slot.1
                        }
                        None => {
                            seen.push((group, 1));
                            1
                        }
                    };
                    let key = if n > 1 { format!("{}#{n}", py_str(group)) } else { py_str(group) };
                    path.push(Seg::K(key));
                    if let Some(m) = x.as_object() {
                        out.insert(path.clone(), Leaf::T(mod_text(m)));
                    }
                    path.pop();
                }
            } else {
                for (k, x) in a.iter().enumerate() {
                    path.push(Seg::I(k));
                    flatten(x, path, out);
                    path.pop();
                }
            }
        }
        _ => {
            out.insert(path.clone(), Leaf::V(v));
        }
    }
}

/// combat_log.changes' label of a changed path.
fn label(path: &[Seg], ids: &[String]) -> String {
    let word = |s: &Seg| match s {
        Seg::K(k) => k.clone(),
        Seg::I(i) => i.to_string(),
    };
    if let [Seg::K(top), Seg::I(k), rest @ ..] = path {
        if top == "units" || top == "actors" {
            let mut parts = vec![ids.get(*k).cloned().unwrap_or_default()];
            parts.extend(rest.iter().filter(|s| **s != Seg::K("native".into())).map(word));
            return parts.join(".");
        }
    }
    path.iter().map(word).collect::<Vec<_>>().join(".")
}

/// Whether `combat_log.visible(combat_log.changes(before, after, ids))` holds
/// anything: a change the readable log shows.
fn visible_change(before: &Value, after: &Value, ids: &[String]) -> bool {
    let (mut a, mut b) = (HashMap::new(), HashMap::new());
    for (state, out) in [(before, &mut a), (after, &mut b)] {
        for (k, v) in state.as_object().into_iter().flatten() {
            if !QUIET.contains(&k.as_str()) {
                let mut path = vec![Seg::K(k.clone())];
                flatten(v, &mut path, out);
            }
        }
    }
    let shown = |path: &[Seg]| {
        let name = label(path, ids);
        let last = name.rsplit('.').next().unwrap_or("");
        !BOOKKEEPING.contains(&last)
    };
    a.iter().any(|(p, x)| !b.get(p).is_some_and(|y| leaf_eq(x, y)) && shown(p))
        || b.keys().any(|p| !a.contains_key(p) && shown(p))
}

// ------------------------------------------------------------ combat_log.line

/// One record of an accepted turn (combat_log.attempt's entry), as far as
/// the readable log reads it.
struct Entry<'a> {
    event: Option<&'a Value>,
    dice: bool,
    change: bool,
}

fn name(ids: &[String], k: Option<&Value>) -> String {
    let k = k.unwrap_or(&Value::Null);
    match whole(k) {
        Some(n) if n >= 0 && (n as usize) < ids.len() => ids[n as usize].clone(),
        _ => py_str(k),
    }
}

fn window(time: Option<&Value>) -> String {
    let known = match time.and_then(Value::as_str) {
        Some("main") => "main action",
        Some("swift") => "swift action",
        Some("before") => "reaction to an attack roll",
        Some("miss") => "reaction to a miss",
        Some("hurt") => "reaction to being hurt",
        Some("opponent_end") => "at the opponent's turn end",
        Some("save") => "on a save",
        Some("targeted") => "when targeted",
        _ => return py_str(time.unwrap_or(&Value::Null)),
    };
    known.to_string()
}

/// The short line for one event, or None for bookkeeping events.
fn line(ids: &[String], e: &Value, bound: Option<&(String, String)>) -> Option<String> {
    let m = e.as_object()?;
    let has = |k: &str| m.contains_key(k);
    let get = |k: &str| m.get(k);
    if has("attacker") {
        let (mut attacker, mut target) = (text(e, "attacker"), text(e, "target"));
        if py_eq(&e["attacker"], &e["target"]) {
            if let Some((a, t)) = bound {
                (attacker, target) = (a.clone(), t.clone());
            }
        }
        let attack = if truthy(get("label")) { text(e, "label") } else { "attack".into() };
        let who = format!("{attacker} → {target}: {attack}");
        let roll = format!(
            "{}{}={} vs AC {}",
            text(e, "d20_raw"),
            signed(&e["to_hit_mod"]),
            text(e, "d20_total"),
            text(e, "target_ac")
        );
        if !truthy(get("hit_chassis")) {
            return Some(format!("{who} — {roll}: miss"));
        }
        if get("result").and_then(Value::as_str) == Some("phase") {
            // Hit the AC, then lost to the miss chance: no defense or damage was rolled.
            return Some(format!("{who} — {roll}: hit, lost to the miss chance"));
        }
        let mut bits = vec![format!("{roll}: hit")];
        if truthy(get("confirmed_crit")) {
            bits.push("critical".into());
        }
        let defended = truthy(get("defended"));
        if truthy(get("defense_rolled")) {
            let defense = if truthy(get("active_defense")) { text(e, "active_defense") } else { "defense".into() };
            bits.push(format!(
                "{defense} {} vs {}: {}",
                text(e, "defense_total"),
                text(e, "defense_target"),
                if defended { "defended" } else { "failed" }
            ));
        }
        if !defended && truthy(get("armour")) {
            // Armour Points at the hit (location, Pen and Primitive applied).
            let a = &e["armour"];
            let location = if truthy(a.get("location")) { format!("hits {}, ", text(a, "location")) } else { String::new() };
            bits.push(format!("{location}armour {}, DR {}", text(a, "points"), text(a, "dr")));
        }
        if !defended && truthy(get("dr_overcome")) {
            // DR the strike's properties overcome (abilities DR_BYPASS).
            let parts: Vec<String> = e["dr_overcome"]
                .as_array()
                .into_iter()
                .flatten()
                .map(|x| format!("DR {}/{}", text(x, "dr"), text(x, "bypass")))
                .collect();
            bits.push(format!("overcomes {}", parts.join(", ")));
        }
        if !defended && get("armor_divisor").is_some_and(|d| !d.is_null()) {
            bits.push(format!("armor divisor ({})", text(e, "armor_divisor")));
        }
        if !defended && truthy(get("dropped_dice")) {
            let dropped: Vec<String> = e["dropped_dice"].as_array().into_iter().flatten().map(py_str).collect();
            bits.push(format!("dropped die {}", dropped.join(", ")));
        }
        if !defended {
            let zero = json!(0);
            let bonus = get("fury").and_then(|f| f.get("bonus_damage")).unwrap_or(&zero);
            let subdued = if truthy(get("nonlethal_damage")) {
                format!("{} nonlethal; ", text(e, "nonlethal_damage"))
            } else {
                String::new()
            };
            bits.push(format!(
                "{} damage ({subdued}{target} {} HP)",
                py_str(&add(&e["damage_dealt"], bonus)),
                text(e, "target_hp_after")
            ));
        }
        return Some(format!("{who} — {}", bits.join("; ")));
    }
    if has("ability") {
        let cost: Vec<String> = match get("cost") {
            Some(Value::Object(c)) => c.iter().map(|(k, v)| format!("{k} {}", py_str(v))).collect(),
            _ => Vec::new(),
        };
        let spends = if cost.is_empty() { ")".to_string() } else { format!("; spends {})", cost.join(", ")) };
        return Some(format!("{} uses {} ({}{spends}", name(ids, get("actor")), text(e, "ability"), window(get("time"))));
    }
    if has("effect") && has("target") {
        return Some(format!(
            "{} → {}: {} {}",
            name(ids, get("actor")),
            name(ids, get("target")),
            text(e, "effect"),
            text(e, "value")
        ));
    }
    if has("save") && has("roll") && has("bonus") && has("dc") {
        let total = add(&e["roll"], &e["bonus"]);
        let verdict = if at_least(&total, &e["dc"]) { "succeeds" } else { "fails" };
        return Some(format!(
            "{} {} save {}{}={} vs DC {}: {verdict}",
            name(ids, get("actor")),
            text(e, "save"),
            text(e, "roll"),
            signed(&e["bonus"]),
            py_str(&total),
            text(e, "dc")
        ));
    }
    if has("opening") {
        return Some(format!("{} opening: {}", name(ids, get("actor")), text(e, "opening")));
    }
    if has("decision") || has("target_id") {
        return None;
    }
    if has("origin") && has("move") {
        let feet = get("feet").and_then(Value::as_f64).unwrap_or(0.0);
        return Some(format!(
            "{} moves {} → {} ({feet:.1} ft)",
            name(ids, get("actor")),
            text(e, "origin"),
            text(e, "move")
        ));
    }
    if has("ready") && m.len() <= 2 {
        return Some(format!("{} readies {}", name(ids, get("actor")), dumps(&e["ready"], &READY)));
    }
    if has("receipt") {
        let hp: Vec<String> = ids
            .iter()
            .zip(e.get("hp").and_then(Value::as_array).into_iter().flatten())
            .map(|(who, v)| format!("{who} {}", py_str(v)))
            .collect();
        return Some(format!("Journal event {} resolves (HP: {})", text(e, "receipt"), hp.join(", ")));
    }
    if has("interrupt") {
        let x = &e["interrupt"];
        let trigger = if x.get("event").and_then(Value::as_str) == Some("@move") { "movement".into() } else { text(x, "event") };
        return Some(format!(
            "{}'s readied action interrupts {} (trigger: {trigger})",
            text(x, "actor"),
            text(x, "before")
        ));
    }
    if has("opportunity_attack") {
        return Some(format!(
            "{} takes an attack of opportunity with {} ({}: {})",
            name(ids, get("actor")),
            text(e, "opportunity_attack"),
            text(e, "provoked_by"),
            text(e, "provoked_by_action")
        ));
    }
    if has("concentration") {
        let verdict = if at_least(&e["concentration"], &e["dc"]) { "keeps" } else { "loses" };
        let what = if truthy(get("interrupted")) { text(e, "interrupted") } else { "the casting".into() };
        return Some(format!(
            "{} Concentration {} vs DC {}: {verdict} {what}",
            name(ids, get("actor")),
            text(e, "concentration"),
            text(e, "dc")
        ));
    }
    if has("cancelled") {
        let why = if truthy(get("reason")) { format!(" ({})", text(e, "reason")) } else { String::new() };
        return Some(format!("{}'s {} is lost{why}", name(ids, get("actor")), text(e, "cancelled")));
    }
    if has("sr") && has("roll") {
        let pen = if truthy(get("penetration")) {
            format!("+{} (spell penetration)", text(e, "penetration"))
        } else {
            String::new()
        };
        return Some(format!(
            "Spell resistance {}: caster level check {}+{}{pen}",
            text(e, "sr"),
            text(e, "roll"),
            text(e, "cl")
        ));
    }
    // kernel_bridge._events_like: a spell resistance record keeps its own key order.
    let order = if has("spell") && has("roll") { like(m, &SPELL) } else { m.keys().collect() };
    let shown: Vec<String> = order
        .into_iter()
        .filter(|k| k.as_str() != "actor")
        .take(3)
        .map(|k| format!("{k} {}", field_text(k, &m[k])))
        .collect();
    Some(format!("{}: {}", name(ids, get("actor")), shown.join(", ")))
}

/// combat_log.actions: one turn's records grouped into readable actions
/// (the text of each). Records without a line of their own pass their dice
/// and state changes to the next action.
fn actions(ids: &[String], entries: &[Entry]) -> Vec<String> {
    // (text, the ability record that caused it)
    let mut out: Vec<(String, Option<&Value>)> = Vec::new();
    let (mut dice, mut change) = (false, false);
    let mut bound: Option<(String, String)> = None;
    for entry in entries {
        dice |= entry.dice;
        change |= entry.change;
        let e = entry.event;
        if e.is_some_and(|e| e.get("decision").is_some()) {
            continue;
        }
        if let Some(target) = e.and_then(|e| e.get("target_id")) {
            bound = Some((name(ids, e.and_then(|e| e.get("actor"))), py_str(target)));
        }
        let text = e.and_then(|e| line(ids, e, bound.as_ref()));
        let Some(text) = text else {
            if e.is_some() {
                continue;
            }
            // End of turn with nothing left to show.
            if dice || change {
                out.push(("End of turn".into(), None));
            }
            break;
        };
        let Some(e) = e else { continue };
        if let Some(last) = out.last_mut() {
            if e.get("effect").and_then(Value::as_str) == Some("profile") {
                // The attack profile a strike resolved with: detail, not an action.
                (dice, change) = (false, false);
                continue;
            }
            let same_actor = last.1.is_some_and(|ability| {
                py_eq(ability.get("actor").unwrap_or(&Value::Null), e.get("actor").unwrap_or(&Value::Null))
            });
            if e.get("effect").is_some() && e.get("target").is_some() && same_actor {
                // An effect record joins the ability that caused it.
                last.0.push_str(&format!(
                    " → {}: {} {}",
                    name(ids, e.get("target")),
                    self::text(e, "effect"),
                    self::text(e, "value")
                ));
                (dice, change) = (false, false);
                continue;
            }
        }
        out.push((text, e.get("ability").map(|_| e)));
        (dice, change) = (false, false);
    }
    out.into_iter().map(|(text, _)| text).collect()
}

// ------------------------------------------------------------ fight.run

struct Outcome {
    lines: Vec<String>,
    winner: String,
}

/// combat_log.record with the `approach` planner on kernel turns, and
/// fight.prose / fight.winner of the result.
fn run(opening: &J) -> Result<Outcome, String> {
    let order = key_order(opening);
    let mut state = to_value(opening);
    let sheets = Rc::new(state.as_object_mut().and_then(|m| m.remove("sheets")).unwrap_or(Value::Null));
    let ids: Vec<String> =
        state["actors"].as_array().into_iter().flatten().map(|x| x["id"].as_str().unwrap_or("").to_string()).collect();
    let mut lines = Vec::new();
    let mut turns = 0;
    while state["winner"].is_null() && turns < LIMIT {
        let mut accepted = None;
        for plan in approach(&state, &sheets, &order)? {
            let reply = turn::run(state.clone(), Rc::clone(&sheets), plan, true, order.clone());
            if let Some(why) = reply.get("unsupported") {
                return Err(refused("the kernel refused this fight", &py_str(why)));
            }
            if reply.get("rejected").is_none() {
                accepted = Some(reply);
                break;
            }
        }
        let Some(mut reply) = accepted else {
            return Err("every declaration was rejected".into());
        };
        let points = reply["checkpoints"].as_array().cloned().unwrap_or_default();
        let mut entries = Vec::new();
        let mut seen = 0;
        for pair in points.windows(2) {
            let point = &pair[1];
            if point["kind"] == "exception" {
                break;
            }
            let drawn = point["dice"].as_array().map_or(0, Vec::len);
            entries.push(Entry {
                event: (point["kind"] == "event").then(|| &point["payload"]),
                dice: drawn > seen,
                change: visible_change(&pair[0]["state"], &point["state"], &ids),
            });
            seen = drawn;
        }
        let log = &reply["log"];
        let (round, actor) = (py_str(&log["round"]), py_str(&log["id"]));
        for text in actions(&ids, &entries) {
            lines.push(format!("Round {round}, {actor}: {text}"));
        }
        state = reply.as_object_mut().and_then(|m| m.remove("state")).unwrap_or(Value::Null);
        turns += 1;
    }
    let winner = match state["winner"].as_str() {
        None => "no winner (turn limit)".to_string(),
        Some(team) if team == "a" || team == "b" => state["actors"]
            .as_array()
            .into_iter()
            .flatten()
            .filter(|x| x["team"].as_str() == Some(team))
            .map(|x| py_str(&x["id"]))
            .collect::<Vec<_>>()
            .join(" and "),
        Some(team) => team.to_string(),
    };
    Ok(Outcome { lines, winner })
}

// ------------------------------------------------------------ command line

const USAGE: &str = "usage: new-path-fight [--fighters DIR] A B [vs ...] [--seed N] [--count K]\n\
Names before vs fight names after it; without vs the first name fights the rest.\n\
The fighter files come from: python fight.py --export-fighters [DIR]\n\
Left to python fight.py: names with + or @, sheet .json paths, Arik against Rilvyr\n\
(the scripted pit), --markdown, --python, and fights the kernel refuses.";

/// `private/fighters` beside the private Codex build: $NEW_PATH_FIGHTERS,
/// else the nearest folder above the executable or the working folder.
fn default_dir() -> PathBuf {
    if let Some(dir) = std::env::var_os("NEW_PATH_FIGHTERS") {
        return PathBuf::from(dir);
    }
    let starts = [std::env::current_exe().ok(), std::env::current_dir().ok()];
    for start in starts.iter().flatten() {
        for base in start.ancestors() {
            let dir = base.join("private").join("fighters");
            if dir.is_dir() {
                return dir;
            }
        }
    }
    PathBuf::from("private").join("fighters")
}

struct Args {
    dir: PathBuf,
    fighters: Vec<String>,
    seed: i64,
    count: i64,
}

fn arguments() -> Result<Args, String> {
    let mut args = Args { dir: PathBuf::new(), fighters: Vec::new(), seed: 0, count: 1 };
    let mut dir = None;
    let mut words = std::env::args().skip(1);
    while let Some(word) = words.next() {
        let (flag, inline) = match word.split_once('=') {
            Some((f, v)) if f.starts_with("--") => (f.to_string(), Some(v.to_string())),
            _ => (word.clone(), None),
        };
        let mut value = |what: &str| inline.clone().or_else(|| words.next()).ok_or(format!("{what} needs a value"));
        match flag.as_str() {
            "--seed" => args.seed = value("--seed")?.parse().map_err(|_| "--seed needs a whole number")?,
            "--count" => args.count = value("--count")?.parse().map_err(|_| "--count needs a whole number")?,
            "--fighters" => dir = Some(PathBuf::from(value("--fighters")?)),
            "-h" | "--help" => return Err(USAGE.into()),
            "--markdown" | "--python" | "--list" | "--export-fighters" => {
                return Err(format!("{flag} is python fight.py's; this command runs a named fight on the kernel"))
            }
            f if f.starts_with("--") => return Err(format!("unknown option {f}\n{USAGE}")),
            _ => args.fighters.push(if word.ends_with(".json") { word } else { word.to_lowercase() }),
        }
    }
    args.dir = dir.unwrap_or_else(default_dir);
    Ok(args)
}

/// fight.teams.
fn teams(fighters: &[String]) -> Result<(Vec<String>, Vec<String>), String> {
    let (a, b) = match fighters.iter().position(|x| x == "vs") {
        Some(k) => (fighters[..k].to_vec(), fighters[k + 1..].to_vec()),
        None => (fighters.iter().take(1).cloned().collect(), fighters.iter().skip(1).cloned().collect()),
    };
    if a.is_empty() || b.is_empty() {
        return Err("name at least one fighter on each side".into());
    }
    Ok((a, b))
}

/// fight.print_d35e_notes.
fn notes(out: &mut String, opening: &Opening) {
    for (name, notes) in &opening.notes {
        let prefix = if name.starts_with("Codex ") { "" } else { "D35E " };
        out.push_str(&format!("{prefix}{name}: {}\n", notes.join("; ")));
    }
    if !opening.no_dodge.is_empty() {
        let names: Vec<&str> = opening.no_dodge.iter().map(String::as_str).collect();
        out.push_str(&format!("AC only against ranged attacks (no Dodge score): {}\n", names.join(", ")));
    }
}

fn fight(args: &Args) -> Result<String, String> {
    if args.fighters.is_empty() {
        return Err(USAGE.into());
    }
    let (side_a, side_b) = teams(&args.fighters)?;
    let mut both = [side_a.clone(), side_b.clone()].concat();
    both.sort();
    if both == CAMPAIGN && side_a[0] == "arik" {
        return Err("Arik against Rilvyr is the dated measured pit with its scripted choices: run python fight.py arik rilvyr".into());
    }
    let title = format!("{} vs {}", side_a.join(" and "), side_b.join(" and "));
    let mut out = String::new();
    if args.count == 1 {
        let opening = build(&args.dir, &side_a, &side_b, args.seed)?;
        let outcome = run(&opening.state)?;
        out.push_str(&opening.printed);
        if !opening.skipped.is_empty() {
            out.push_str(&format!("unresolved, skipped: {}\n", opening.skipped.join("; ")));
        }
        notes(&mut out, &opening);
        out.push_str(&format!("{title}, seed {}, on the Rust kernel\n\n", args.seed));
        out.push_str(&outcome.lines.join("\n"));
        out.push_str(&format!("\n\nWinner: {}\n", outcome.winner));
        return Ok(out);
    }
    if args.count < 1 {
        return Err("--count needs at least one fight".into());
    }
    // Winners in first-win order (collections.Counter.most_common keeps it for ties).
    let mut wins: Vec<(String, i64)> = Vec::new();
    let mut skipped = BTreeSet::new();
    let mut last = None;
    let began = std::time::Instant::now();
    for seed in args.seed..args.seed + args.count {
        let opening = build(&args.dir, &side_a, &side_b, seed)?;
        let outcome = run(&opening.state)?;
        out.push_str(&opening.printed);
        match wins.iter_mut().find(|(name, _)| *name == outcome.winner) {
            Some(slot) => slot.1 += 1,
            None => wins.push((outcome.winner, 1)),
        }
        skipped.extend(opening.skipped.iter().cloned());
        last = Some(opening);
    }
    let seconds = began.elapsed().as_secs_f64();
    if !skipped.is_empty() {
        out.push_str(&format!("unresolved, skipped: {}\n", skipped.into_iter().collect::<Vec<_>>().join("; ")));
    }
    if let Some(opening) = &last {
        notes(&mut out, opening);
    }
    out.push_str(&format!("{title}, seeds {}-{}\n\n", args.seed, args.seed + args.count - 1));
    out.push_str("| Winner | Fights | Share |\n|---|---:|---:|\n");
    wins.sort_by(|a, b| b.1.cmp(&a.1));
    for (name, n) in &wins {
        out.push_str(&format!("| {name} | {n} | {:.0}% |\n", 100.0 * *n as f64 / args.count as f64));
    }
    out.push_str(&format!(
        "\nEngine: Rust kernel {}. Time: {seconds:.1} s total, {:.0} ms per fight.\n",
        args.count,
        1000.0 * seconds / args.count as f64
    ));
    Ok(out)
}

fn main() {
    use std::io::Write;
    match arguments().and_then(|args| fight(&args)) {
        Ok(text) => {
            let _ = std::io::stdout().write_all(text.as_bytes());
        }
        Err(message) => {
            eprintln!("{message}");
            std::process::exit(2);
        }
    }
}
