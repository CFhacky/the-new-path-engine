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
//! writes: one per name in `python fight.py --list`, one per `+` addition
//! under `add/`, and `index.json` with the `--list` text. `A+spell` grafts
//! the addition the way fight.py's `graft` does (the converters stay a Python
//! build step; only their compiled rules are read here), `A+spell@creature`
//! names what a summoning spell brings (`summon_list`), and `--list` prints
//! the exported list. `arik rilvyr` is the dated measured pit: its opening
//! (combat_log.pit_state) and its scripted planner (pit.choose, reading the
//! turn through `turn::scout`). Left to Python: sheet `.json` paths,
//! `--markdown`, and any fight the kernel refuses (fight.py runs those on its
//! Python reference; this command says so and stops).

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
    /// The abilities a Codex spell, power, maneuver or feat fighter gives with `+`.
    adds: Option<Vec<String>>,
    /// fight.LEFT_OUT and fight.TABLE_NOTES entries its `+` additions made.
    left_out: Vec<String>,
    table_notes: Vec<String>,
    /// Built with `+`: the exported summons (made for the plain name) no longer hold.
    grafted: bool,
}

fn read_json(path: &Path) -> Result<J, String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let mut de = serde_json::Deserializer::from_str(&text);
    let v = J::deserialize(&mut de).map_err(|e| format!("{}: {e}", path.display()))?;
    de.end().map_err(|e| format!("{}: {e}", path.display()))?;
    Ok(v)
}

/// A name the export can have written as a file.
fn plain(name: &str) -> bool {
    !name.is_empty() && name.chars().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || "._-".contains(c))
}

/// Why the export left a name out (index.json's `failed`).
fn failed(dir: &Path, name: &str) -> Option<String> {
    let index = read_json(&dir.join("index.json")).ok()?;
    index.get("failed")?.get(name)?.as_str().map(String::from)
}

fn load(dir: &Path, name: &str) -> Result<Fighter, String> {
    if name.ends_with(".json") {
        return Err(format!(
            "{name}: a sheet .json path is not exported for the Rust fight command; run python fight.py with the same names"
        ));
    }
    let plain = plain(name);
    let path = dir.join(format!("{name}.json"));
    if !plain || !path.is_file() {
        // The index says why a fighter was not exported.
        return Err(match failed(dir, name) {
            Some(why) => format!("{name} was not exported: {why}"),
            None if dir.join("index.json").is_file() => format!(
                "unknown fighter {name:?}: no {} (names: new-path-fight --list; sheet .json paths run on \
                 python fight.py)",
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
        adds: v.get("adds").map(strings),
        left_out: Vec::new(),
        table_notes: Vec::new(),
        grafted: false,
    })
}

// ------------------------------------------------------------ fight.graft

const SCORES: [&str; 6] = ["str", "dex", "con", "int", "wis", "cha"];

/// `dict(x or {})` as ordered pairs.
fn pairs(x: Option<&J>) -> Vec<(String, J)> {
    match x {
        Some(J::Obj(m)) => m.clone(),
        _ => Vec::new(),
    }
}

/// `list(x or [])`.
fn items(x: Option<&J>) -> Vec<J> {
    match x {
        Some(J::Arr(v)) => v.clone(),
        _ => Vec::new(),
    }
}

/// `{**first, **second}`.
fn merged(first: Vec<(String, J)>, second: Vec<(String, J)>) -> J {
    let mut out = J::Obj(first);
    for (k, v) in second {
        out.set(&k, v);
    }
    out
}

fn card_mut(report: &mut J) -> Result<&mut J, String> {
    report.get_mut("card").ok_or_else(|| "a fighter file has no card".to_string())
}

/// fight.slug.
fn slug(name: &str) -> String {
    let mut out = String::new();
    for c in name.to_lowercase().chars() {
        if c.is_ascii_lowercase() || c.is_ascii_digit() {
            out.push(c);
        } else if !out.ends_with('-') {
            out.push('-');
        }
    }
    out.trim_matches('-').to_string()
}

/// fight.first_or_last: added abilities go first in the fighter's order,
/// except ones that take more than a round to cast, which go last.
fn first_or_last(policy: Vec<J>, added: &[String], rules: Option<&J>) -> J {
    let slow = |k: &str| {
        rules
            .and_then(|r| r.get(k))
            .and_then(|rule| rule.get("seconds"))
            .is_some_and(|s| matches!(s, J::Num(n) if n.as_f64().is_some_and(|f| f > 1.0)))
    };
    let mut out: Vec<J> = added.iter().filter(|k| !slow(k)).map(|k| J::s(k)).collect();
    out.extend(policy);
    out.extend(added.iter().filter(|k| slow(k)).map(|k| J::s(k)));
    J::Arr(out)
}

/// fight._add_rule: one compiled rule on a fighter, first in its policy,
/// with a pool for each cost it names and its casting record.
fn add_rule(f: &mut Fighter, label: &str, mut rule: J, casting: Option<J>) -> Result<(), String> {
    let name = card_name(&f.report)?;
    let card = f.report.get("card").ok_or("a fighter file has no card")?;
    if card.get("abilities").is_some_and(|a| a.has(label)) {
        return Err(format!("{name} already has an ability named {label}"));
    }
    // A Strength change needs every attack to say which score feeds its
    // damage (the engine refuses to guess); the sheet's own attacks may not.
    let unstated = pairs(f.report.get("rules")).iter().any(|(_, r)| {
        items(r.get("effects"))
            .iter()
            .any(|e| e.get("op").and_then(J::as_str) == Some("profile") && !e.has("ability_terms"))
    });
    let score = |e: &J| -> Option<String> {
        let stat = e.get("stat").and_then(J::as_str)?;
        (e.get("op").and_then(J::as_str) == Some("mod") && SCORES.contains(&stat)).then(|| stat.to_string())
    };
    let usable = |e: &J| match score(e) {
        None => true,
        Some(stat) => {
            card.get("attributes").and_then(|a| a.get(&stat)).is_some_and(|x| x.py_int().is_some())
                && !(stat == "str" && unstated)
        }
    };
    let effects = items(rule.get("effects"));
    let kept: Vec<J> = effects.iter().filter(|e| usable(e)).cloned().collect();
    if kept.len() < effects.len() {
        let dropped: BTreeSet<String> = effects.iter().filter(|e| !usable(e)).filter_map(score).collect();
        let dropped = dropped.into_iter().collect::<Vec<_>>().join(", ");
        if kept.is_empty() {
            return Err(format!(
                "{label} only changes {dropped}, which {name} has no score for, or whose attacks do not say \
                 which score adds to their damage"
            ));
        }
        f.left_out.push(format!(
            "{label}: {dropped} change, since {name} has no such score or its attacks do not say which score \
             adds to their damage"
        ));
        rule.set("effects", J::Arr(kept));
    }
    if rule.get("manual").is_some_and(J::truthy) {
        // Converters mark spells manual (cast only when chosen); like the
        // Codex spell converter, let the fighter's own tactics choose it.
        rule.set("adaptive_use", J::Bool(true));
    }
    let costs = keys(rule.get("cost").filter(|c| c.truthy()));
    let rules = merged(vec![(label.to_string(), rule.clone())], pairs(f.report.get("rules")));
    f.report.set("rules", rules);
    if let Some(casting) = casting {
        mapping(&mut f.report, "castings").set(label, casting);
    }
    let policy = first_or_last(
        items(f.report.get("card").and_then(|c| c.get("policy"))),
        &[label.to_string()],
        f.report.get("rules"),
    );
    let card = card_mut(&mut f.report)?;
    let abilities = merged(vec![(label.to_string(), rule)], pairs(card.get("abilities")));
    card.set("abilities", abilities);
    let mut pools = J::Obj(pairs(card.get("pools")));
    for pool in costs {
        if !pools.has(&pool) {
            pools.set(&pool, J::Obj(vec![("max".into(), J::int(30)), ("reset".into(), J::s("day"))]));
        }
    }
    card.set("pools", pools);
    card.set("policy", policy);
    card.set("name", J::s(&format!("{name} with {label}")));
    Ok(())
}

/// fight.graft_codex: the abilities a Codex spell, power, maneuver or
/// metamagic feat fighter has beyond the hobgoblin control it is built on.
fn graft_codex(dir: &Path, f: &mut Fighter, donor_name: &str) -> Result<(), String> {
    let known = plain(donor_name) && dir.join(format!("{donor_name}.json")).is_file();
    let donor = if known { Some(load(dir, donor_name)?) } else { None };
    let Some((donor, added)) = donor.and_then(|d| d.adds.clone().map(|adds| (d, adds))) else {
        return Err(format!(
            "cannot give {}: add a name from the spell, power and maneuver lists in fight.py --list \
             (codex-spell-*, codex-feat-*, prc8-*, templeplus-*, psionic-*, tob-*, 5e-spell-*)",
            turn::python_repr(&json!(donor_name))
        ));
    };
    if added.is_empty() {
        return Err(format!(
            "{donor_name} changes the hobgoblin's own attacks and adds no ability of its own, so it cannot be \
             given to another fighter"
        ));
    }
    f.printed.push_str(&donor.printed);
    let name = card_name(&f.report)?;
    let abilities = f.report.get("card").and_then(|c| c.get("abilities"));
    let taken: Vec<&str> =
        added.iter().filter(|k| abilities.is_some_and(|a| a.has(k))).map(String::as_str).collect();
    if !taken.is_empty() {
        return Err(format!("{name} already has an ability named {}", taken.join(", ")));
    }
    let pick = |from: Option<&J>| -> Vec<(String, J)> {
        added.iter().filter_map(|k| from.and_then(|m| m.get(k)).map(|v| (k.clone(), v.clone()))).collect()
    };
    let donor_card = donor.report.get("card");
    let rules = merged(pick(donor.report.get("rules")), pairs(f.report.get("rules")));
    f.report.set("rules", rules);
    for (k, casting) in pick(donor.report.get("castings")) {
        mapping(&mut f.report, "castings").set(&k, casting);
    }
    let mut sources = items(f.report.get("spell_sources"));
    sources.extend(items(donor.report.get("spell_sources")).into_iter().filter(|x| {
        x.get("name").and_then(J::as_str).is_some_and(|n| added.iter().any(|k| k == n))
    }));
    f.report.set("spell_sources", J::Arr(sources));
    let policy = first_or_last(
        items(f.report.get("card").and_then(|c| c.get("policy"))),
        &added,
        f.report.get("rules"),
    );
    let card = card_mut(&mut f.report)?;
    let abilities = merged(pick(donor_card.and_then(|c| c.get("abilities"))), pairs(card.get("abilities")));
    card.set("abilities", abilities);
    let mut pools = J::Obj(pairs(card.get("pools")));
    for (pool, spec) in pairs(donor_card.and_then(|c| c.get("pools"))) {
        if !pools.has(&pool) {
            pools.set(&pool, spec);
        }
    }
    card.set("pools", pools);
    card.set("policy", policy);
    card.set("name", J::s(&format!("{name} with {}", added.join(", "))));
    Ok(())
}

/// fight.graft: one `+` addition, from the file the export wrote for it.
fn graft(dir: &Path, f: &mut Fighter, donor_name: &str) -> Result<(), String> {
    f.grafted = true;
    let path = dir.join("add").join(format!("{donor_name}.json"));
    let addition = if plain(donor_name) && path.is_file() { Some(read_json(&path)?) } else { None };
    if let Some(want) = donor_name.strip_prefix("table-") {
        // A table-resolved entry: on the card under `noncombat`; the GM applies it.
        let found = addition.as_ref().and_then(|a| Some((a.get("name")?.as_str()?, a.get("table")?, a.get("note")?.as_str()?)));
        let Some((label, item, note)) = found else {
            return Err(format!("no table-resolved Codex entry named {}", turn::python_repr(&json!(want))));
        };
        let name = card_name(&f.report)?;
        let card = card_mut(&mut f.report)?;
        let mut noncombat = J::Obj(pairs(card.get("noncombat")));
        noncombat.set(label, item.clone());
        card.set("noncombat", noncombat);
        f.table_notes.push(format!("{name}{note}"));
        return Ok(());
    }
    if let Some(a) = &addition {
        if let (Some(label), Some(rule)) = (a.get("name").and_then(J::as_str), a.get("rule")) {
            return add_rule(f, label, rule.clone(), a.get("casting").cloned());
        }
    }
    graft_codex(dir, f, donor_name)
}

/// fight.sheet: a fighter by name; `base+extra` gives the base fighter each extra.
fn sheet(dir: &Path, name: &str) -> Result<Fighter, String> {
    if name.ends_with(".json") || !name.contains('+') {
        return load(dir, name);
    }
    let mut parts = name.split('+');
    let mut f = load(dir, parts.next().unwrap_or(""))?;
    for extra in parts {
        graft(dir, &mut f, extra)?;
    }
    Ok(f)
}

/// fight.summon_list: the creatures a fighter's summoning spells bring: the
/// names after `@`, else the creature a spell's name names. Each spell takes
/// a "summons" pool with one cast per group.
fn summon_list(dir: &Path, report: &mut J, mut called: Vec<String>) -> Result<Vec<String>, String> {
    // name: its last summon effect.
    let mut spells: Vec<(String, J)> = Vec::new();
    for (name, rule) in pairs(report.get("rules")) {
        if let Some(e) = items(rule.get("effects"))
            .into_iter()
            .filter(|e| e.get("op").and_then(J::as_str) == Some("summon"))
            .last()
        {
            spells.push((name, e));
        }
    }
    let names = spells.iter().map(|(k, _)| k.as_str()).collect::<Vec<_>>().join(", ");
    if spells.is_empty() {
        if !called.is_empty() {
            return Err(format!("{} has no summoning spell for {}", card_name(report)?, called.join(", ")));
        }
        return Ok(Vec::new());
    }
    let count =
        spells.iter().filter_map(|(_, e)| e.get("count").and_then(J::py_int)).max().unwrap_or(1).max(0) as usize;
    if called.is_empty() {
        for (name, _) in &spells {
            let slug = slug(name);
            let mut words: Vec<&str> = slug.split('-').collect();
            if words[0] == "summon" {
                words.remove(0);
            }
            for k in (1..=words.len()).rev() {
                let guess = words[..k].join("-");
                // fight.py tries sheet(guess) with no campaign cards.
                if plain(&guess) && !CAMPAIGN.contains(&guess.as_str()) && dir.join(format!("{guess}.json")).is_file() {
                    called.push(guess);
                    break;
                }
            }
        }
        if called.is_empty() {
            return Err(format!(
                "say what {names} brings: add @<creature> after the name, for example \
                 <fighter>+<spell>@dire-rat (any name from fight.py --list)"
            ));
        }
    }
    // Each summoning spell can be cast as many times as there are groups to
    // bring; the cast spends a "summons" pool.
    let casts = called.len() as i64;
    for (name, _) in &spells {
        let Some(rule) = report.get_mut("rules").and_then(|r| r.get_mut(name)) else { continue };
        let mut cost = J::Obj(pairs(rule.get("cost")));
        cost.set("summons", J::int(1));
        rule.set("cost", cost.clone());
        if let Some(ability) = report.get_mut("card").and_then(|c| c.get_mut("abilities")).and_then(|a| a.get_mut(name)) {
            if ability.has("effects") {
                ability.set("cost", cost);
            }
        }
    }
    let card = card_mut(report)?;
    let mut pools = J::Obj(pairs(card.get("pools")));
    pools.set("summons", J::Obj(vec![("max".into(), J::int(casts)), ("reset".into(), J::s("day"))]));
    card.set("pools", pools);
    Ok(called.iter().flat_map(|c| std::iter::repeat(c.clone()).take(count)).collect())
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
    left_out: Vec<String>,
    table_notes: Vec<String>,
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
    let (mut left_out, mut table_notes) = (Vec::new(), Vec::new());
    for (team, side, x) in [("a", side_a, 0i64), ("b", side_b, 5i64)] {
        let mut row = 0i64;
        for spec in side {
            let mut words = spec.split('@');
            let name = words.next().unwrap_or("");
            let called: Vec<String> = words.map(String::from).collect();
            let mut lead = sheet(dir, name)?;
            let creatures = if called.is_empty() && !lead.grafted {
                // The export worked this out for the plain name.
                if let Some(why) = &lead.summons_error {
                    return Err(why.clone());
                }
                match lead.summons.take() {
                    Some((creatures, report)) => {
                        lead.report = report;
                        creatures
                    }
                    None => Vec::new(),
                }
            } else {
                summon_list(dir, &mut lead.report, called)?
            };
            let mut entries = vec![(lead, false)];
            for creature in &creatures {
                entries.push((sheet(dir, creature)?, true));
            }
            let mut caster = J::Null;
            for (f, summoned) in entries {
                printed.push_str(&f.printed);
                left_out.extend(f.left_out);
                table_notes.extend(f.table_notes);
                let mut report = f.report;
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
                return Ok(Opening { printed, state, skipped, notes, no_dodge, left_out, table_notes });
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

/// combat_log.pit_state(SAMPLE with this seed): pit.setup on the measured,
/// default-school cards at a 5 ft gap, adaptive, revision 1, choices traced.
/// The exported `arik` and `rilvyr` files hold pit.prepare("measured",
/// "default") and pit.actors(reports, 5) as fight.campaign builds them.
fn pit_opening(dir: &Path, seed: i64) -> Result<Opening, String> {
    let (arik, rilvyr) = (load(dir, "arik")?, load(dir, "rilvyr")?);
    let request = J::Obj(vec![
        ("reports".into(), J::Arr(vec![arik.report, rilvyr.report])),
        ("actors".into(), J::Arr(vec![arik.actor, rilvyr.actor])),
        ("seed".into(), J::int(seed)),
        ("scoped".into(), J::Bool(true)),
    ]);
    let mut state = match start::create(&request) {
        Ok(state) => state,
        Err(start::Stop::Unsupported(why)) => return Err(refused("the native encounter start does not cover the pit", &why)),
        Err(start::Stop::Error(message)) => return Err(format!("the encounter cannot start: {message}")),
    };
    // pit.settings(adaptive=True, revision=1), then trace=True.
    state.set("adaptive", J::Bool(true));
    state.set("tactics_revision", J::int(1));
    state.set("trace_choices", J::Bool(true));
    Ok(Opening {
        printed: String::new(),
        state,
        skipped: Vec::new(),
        notes: BTreeMap::new(),
        no_dodge: BTreeSet::new(),
        left_out: Vec::new(),
        table_notes: Vec::new(),
    })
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

// ------------------------------------------------------------ pit.choose

/// combat_log.SAMPLE's mode.
const PIT_MODE: &str = "measured";

/// `k in x` for a list or a mapping.
fn holds(x: Option<&Value>, k: &str) -> bool {
    match x {
        Some(Value::Array(a)) => a.iter().any(|v| v.as_str() == Some(k)),
        Some(Value::Object(m)) => m.contains_key(k),
        _ => false,
    }
}

fn point(v: &Value) -> [f64; 3] {
    let mut p = [0.0; 3];
    for (k, x) in v.as_array().into_iter().flatten().take(3).enumerate() {
        p[k] = x.as_f64().unwrap_or(0.0);
    }
    p
}

fn plan_of(pairs: &[(&str, Value)]) -> Map<String, Value> {
    pairs.iter().map(|(k, v)| (k.to_string(), v.clone())).collect()
}

/// pit.choose: the pit's scripted declaration for the turn about to run.
/// `disarmed` is whether any earlier turn's events used Weapon Disarm.
fn pit_choose(
    state: &Value,
    sheets: &Rc<Value>,
    order: &Value,
    mode: &str,
    disarmed: bool,
) -> Result<Vec<Map<String, Value>>, String> {
    let mut t = match turn::scout(state.clone(), Rc::clone(sheets), order.clone()) {
        Ok(t) => t,
        Err(turn::Stop::Unsupported(why)) => return Err(refused("the kernel refused this fight", &why)),
        Err(turn::Stop::Rejected(why)) => return Err(format!("the state cannot take a turn: {why}")),
    };
    let i = t.actor();
    let other = 1 - i;
    let s = t.state().clone();
    let (people, unit) = (&s["actors"], &s["units"][i]);
    let sees = t.sees(i, other);
    let here = &people[i]["position"];
    let x = &here[0];
    let y = if sees { &people[other]["position"][0] } else { x };
    let (xf, yf) = (x.as_f64().unwrap_or(0.0), y.as_f64().unwrap_or(0.0));
    let debt = truthy(unit.get("swift_debt"));
    let dropped = |who: &str, form: &str| s.get("dropped").and_then(|d| d.get(who)).and_then(|d| d.get(form)).cloned();
    let crippled = t.crippled(i);
    let mut plan = Map::new();
    if (xf - yf).abs() > 5.0
        && !truthy(unit.get("prone"))
        && unit.get("held_by").is_none()
        && unit.get("holding").is_none()
    {
        // min(abs(x - y) - 5, cap), then x + int(math.copysign(travel, y - x)).
        let cap = if i != 0 { 60.0 } else { 70.0 };
        let gap = (xf - yf).abs() - 5.0;
        let travel = if cap < gap { cap } else { gap };
        let step = travel.copysign(yf - xf).trunc();
        let to = match whole(x) {
            Some(n) => json!((n + step as i128) as i64),
            None => json!(xf + step),
        };
        plan.insert("move".into(), json!([to, 0, 0]));
        if i != 0
            && t.rules(i).get("Quicksilver Motion").is_some()
            && !debt
            && !holds(unit.get("spent"), "Quicksilver Motion")
        {
            plan.insert("stride".into(), json!("Quicksilver Motion"));
        }
    }
    if i == 0 && mode == "recover" && dropped("Arik", "narrow").is_some() && crippled.is_empty() {
        plan = plan_of(&[("retrieve", json!("narrow"))]);
    }
    if i == 0 && crippled.is_empty() && plan.is_empty() {
        if let Some(storm) = dropped("Arik", "storm") {
            if turn::distance(point(here), point(&storm)) <= 5.0 {
                plan = plan_of(&[("retrieve", json!("storm")), ("main", json!("storm single"))]);
            }
        }
    }
    if t.adaptive(i) && !debt && sees {
        if let Some(dest) = plan.get("move").cloned() {
            let far = turn::distance(point(here), point(&dest));
            let reach = people[i].get("shadow_step").and_then(Value::as_f64).unwrap_or(0.0);
            let dark = |p: &Value| t.tags(p).iter().any(|tag| tag == "dark");
            if 0.0 < far
                && far <= reach
                && dark(here)
                && dark(&dest)
                && !t.tags(&dest).iter().any(|tag| tag == "solid" || tag == "barrier")
                && t.clear(here, &dest, &["no_teleport"])
            {
                plan = plan_of(&[("shadow", dest)]);
            }
        }
    }
    if i == 1
        && plan.is_empty()
        && t.rules(i).get("Reserve single").is_some()
        && unit.get("form").and_then(Value::as_str) == Some("empty")
        && t.sees(i, 0)
        && turn::distance(point(here), point(&people[0]["position"]))
            <= people[i].get("reach").and_then(Value::as_f64).unwrap_or(5.0)
        && !crippled.iter().any(|limb| limb == "Arm/Weapon Hand")
        && dropped("Rilvyr", "reserve_sword").is_none()
    {
        let main = if t.nonlethal_condition(i).as_deref() == Some("staggered") { "pass" } else { "Reserve single" };
        plan = plan_of(&[("form", json!("reserve_sword")), ("main", json!(main)), ("target", json!("Arik"))]);
    }
    if i == 1 && plan.is_empty() {
        if let Some(rule) = t.rules(i).get("Weapon Disarm").cloned() {
            let form = unit["form"].as_str().unwrap_or("");
            if holds(rule.get("forms"), form) && t.disarm_available(i, 0) && !disarmed {
                plan = plan_of(&[("main", json!("Weapon Disarm")), ("target", json!("Arik"))]);
            }
        }
    }
    Ok(vec![plan])
}

/// `--pit-plan FILE`: pit.choose for each recorded case in FILE
/// (`{"cases": [{"state", "mode", "disarmed"}]}`), printed as a JSON list.
/// tests/test_rust_pit.py holds it to pit.choose on fights whose scripted
/// choices the gap-5 pit never reaches (closing, shadow step, disarm).
fn pit_plans(path: &Path) -> Result<String, String> {
    let file = read_json(path)?;
    let mut plans = Vec::new();
    for case in items(file.get("cases")) {
        let opening = case.get("state").ok_or("a case without a state")?;
        let order = key_order(opening);
        let mut state = to_value(opening);
        let sheets = Rc::new(state.as_object_mut().and_then(|m| m.remove("sheets")).unwrap_or(Value::Null));
        let mode = case.get("mode").and_then(J::as_str).unwrap_or(PIT_MODE);
        let disarmed = case.get("disarmed").is_some_and(J::truthy);
        let mut tried = pit_choose(&state, &sheets, &order, mode, disarmed)?;
        plans.push(Value::Object(tried.pop().unwrap_or_default()));
    }
    serde_json::to_string(&plans).map(|text| text + "\n").map_err(|why| why.to_string())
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
        if !defended && truthy(get("aligned_dice")) {
            // Extra dice against an alignment, before DR (abilities ALIGNED_DICE).
            let parts: Vec<String> = e["aligned_dice"]
                .as_array()
                .into_iter()
                .flatten()
                .map(|x| {
                    let names: Vec<String> = x["alignments"].as_array().into_iter().flatten().map(py_str).collect();
                    format!("+{} against {} ({})", text(x, "value"), names.join("/"), text(x, "raw"))
                })
                .collect();
            bits.push(format!("{} before DR", parts.join(", ")));
        }
        if !defended && truthy(get("extra_dice")) {
            // Untyped extra dice, before DR (abilities EXTRA_DICE).
            let parts: Vec<String> = e["extra_dice"]
                .as_array()
                .into_iter()
                .flatten()
                .map(|x| format!("+{} ({})", text(x, "value"), text(x, "raw")))
                .collect();
            bits.push(format!("{} before DR", parts.join(", ")));
        }
        if !defended && truthy(get("drained")) {
            bits.push(format!("wielder heals {}", text(e, "drained")));
        }
        if !defended && truthy(get("dropped_dice")) {
            let dropped: Vec<String> = e["dropped_dice"].as_array().into_iter().flatten().map(py_str).collect();
            bits.push(format!("dropped die {}", dropped.join(", ")));
        }
        if !defended && get("result").and_then(Value::as_str) == Some("negated after defense") {
            // combat_log.line: the strike hit and was then negated (a ray's
            // spell resistance held); the event has no HP after it.
            bits.push("negated after defense".to_string());
        } else if !defended {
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
    if has("tester") && has("target_number") {
        // combat_log.line: a d100 test (abilities D100_TEST) or its retest (RETEST).
        let kind = if truthy(get("kind")) { format!(" ({})", text(e, "kind")) } else { String::new() };
        let verb = if has("retest") { "retests" } else { "tests" };
        let head = format!("{} {verb} {}{kind}", name(ids, get("tester")), text(e, "test").to_uppercase());
        if get("result").and_then(Value::as_str) == Some("passed") {
            return Some(format!("{head}: passes unrolled"));
        }
        let reroll = if has("first_roll") {
            format!(" (re-rolled {}, {})", text(e, "first_roll"), text(e, "reroll"))
        } else {
            String::new()
        };
        let verdict = if get("result").and_then(Value::as_str) == Some("success") { "succeeds" } else { "fails" };
        return Some(format!("{head} {} vs {}{reroll}: {verdict}", text(e, "roll"), text(e, "target_number")));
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

/// Which planner declares the turns: fight.approach, or the pit's
/// combat_log.pit_planner(mode, 200) for Arik against Rilvyr.
#[derive(Clone, Copy, PartialEq)]
enum Planner {
    Approach,
    Pit,
}

/// combat_log.record with the planner on kernel turns, and fight.prose /
/// fight.winner of the result.
fn run(opening: &J, planner: Planner) -> Result<Outcome, String> {
    let order = key_order(opening);
    let mut state = to_value(opening);
    let sheets = Rc::new(state.as_object_mut().and_then(|m| m.remove("sheets")).unwrap_or(Value::Null));
    let ids: Vec<String> =
        state["actors"].as_array().into_iter().flatten().map(|x| x["id"].as_str().unwrap_or("").to_string()).collect();
    let mut lines = Vec::new();
    let mut turns = 0;
    // pit.choose's `logs`: an earlier turn's events used Weapon Disarm.
    let mut disarmed = false;
    while state["winner"].is_null() && turns < LIMIT {
        let mut accepted = None;
        let plans = match planner {
            Planner::Approach => approach(&state, &sheets, &order)?,
            Planner::Pit => pit_choose(&state, &sheets, &order, PIT_MODE, disarmed)?,
        };
        for plan in plans {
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
            if point["kind"] == "event" && point["payload"]["ability"] == "Weapon Disarm" {
                disarmed = true;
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
       new-path-fight [--fighters DIR] --list\n\
Names before vs fight names after it; without vs the first name fights the rest.\n\
A+spell gives a fighter a spell, power, maneuver or feat from --list (several with more +);\n\
A+spell@creature names what a summoning spell brings.\n\
The fighter files come from: python fight.py --export-fighters [DIR]\n\
arik rilvyr is the dated measured pit with its scripted choices.\n\
Left to python fight.py: sheet .json paths, --markdown, --python, --gm,\n\
and fights the kernel refuses.";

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
    list: bool,
    /// `--pit-plan FILE`: the pit planner's answers for recorded states.
    plan: Option<PathBuf>,
}

fn arguments() -> Result<Args, String> {
    let mut args = Args { dir: PathBuf::new(), fighters: Vec::new(), seed: 0, count: 1, list: false, plan: None };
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
            "--pit-plan" => args.plan = Some(PathBuf::from(value("--pit-plan")?)),
            "-h" | "--help" => return Err(USAGE.into()),
            "--list" => args.list = true,
            "--markdown" | "--python" | "--gm" | "--export-fighters" => {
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
    // Each note once, in the order the fighters were built.
    let once = |list: &[String]| {
        let mut seen: Vec<String> = Vec::new();
        for note in list {
            if !seen.contains(note) {
                seen.push(note.clone());
            }
        }
        seen
    };
    for note in once(&opening.table_notes) {
        out.push_str(&format!("GM applies at the table: {note}\n"));
    }
    for (name, notes) in &opening.notes {
        let prefix = if name.starts_with("Codex ") { "" } else { "D35E " };
        out.push_str(&format!("{prefix}{name}: {}\n", notes.join("; ")));
    }
    for note in once(&opening.left_out) {
        out.push_str(&format!("Left out: {note}\n"));
    }
    if !opening.no_dodge.is_empty() {
        let names: Vec<&str> = opening.no_dodge.iter().map(String::as_str).collect();
        out.push_str(&format!("AC only against ranged attacks (no Dodge score): {}\n", names.join(", ")));
    }
}

fn fight(args: &Args) -> Result<String, String> {
    if let Some(path) = &args.plan {
        return pit_plans(path);
    }
    if args.list {
        // What python fight.py --list printed when the fighters were exported.
        let index = read_json(&args.dir.join("index.json")).map_err(|why| {
            format!("{why}\nwrite the fighter files with python fight.py --export-fighters, or name the folder with --fighters DIR")
        })?;
        return match index.get("list").and_then(J::as_str) {
            Some(text) => Ok(text.to_string()),
            None => Err(format!(
                "{} has no list; export the fighters again with python fight.py --export-fighters",
                args.dir.join("index.json").display()
            )),
        };
    }
    if args.fighters.is_empty() {
        return Err(USAGE.into());
    }
    let (side_a, side_b) = teams(&args.fighters)?;
    let mut both = [side_a.clone(), side_b.clone()].concat();
    both.sort();
    // fight.pit_pair: the dated measured pit with its scripted choices.
    let pit = both == CAMPAIGN && side_a[0] == "arik";
    let planner = if pit { Planner::Pit } else { Planner::Approach };
    let open = |seed: i64| if pit { pit_opening(&args.dir, seed) } else { build(&args.dir, &side_a, &side_b, seed) };
    let title = format!("{} vs {}", side_a.join(" and "), side_b.join(" and "));
    let mut out = String::new();
    if args.count == 1 {
        let opening = open(args.seed)?;
        let outcome = run(&opening.state, planner)?;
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
        let opening = open(seed)?;
        let outcome = run(&opening.state, planner)?;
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
