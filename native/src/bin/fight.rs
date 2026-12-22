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
//! the exported list. `--markdown` prints `combat_log.markdown`'s page (the
//! trace's attempts, dice positions, state changes in the key order
//! `kernel_bridge` gives a kernel turn, and the two state fingerprints),
//! `--gm` pauses for the table-resolved effects as fight.py does, and a sheet
//! `.json` path reads the file `python fight.py --export-fighters --sheet
//! PATH` wrote for it (sheet compilation stays a Python build step). `arik rilvyr` is the dated measured pit: its opening
//! (combat_log.pit_state) and its scripted planner (pit.choose, reading the
//! turn through `turn::scout`). Left to Python: `--python`, and any fight the
//! kernel refuses (fight.py runs those on its Python reference; this command
//! says so and stops).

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
    translation_notes: Vec<String>,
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

/// The name the full export wrote a fighter under, for a name fight.py
/// accepts but `--list` does not print (index.json's `aliases`).
fn alias(dir: &Path, name: &str) -> Option<String> {
    let index = read_json(&dir.join("index.json")).ok()?;
    index.get("aliases")?.get(name)?.as_str().map(String::from)
}

/// The command that writes a sheet file's fighter (fight.py's `--sheet`).
fn sheet_command(dir: &Path, name: &str) -> String {
    let folder = if dir == default_dir() { String::new() } else { format!(" {}", dir.display()) };
    format!("python fight.py --export-fighters{folder} --sheet {name}")
}

/// A sheet `.json` path: the fighter `python fight.py --export-fighters
/// --sheet PATH` compiled from it, filed under the SHA-256 of the sheet's
/// bytes, so an edited sheet is never fought with its old export.
fn load_sheet(dir: &Path, name: &str) -> Result<Fighter, String> {
    let Ok(bytes) = std::fs::read(name) else {
        return Err(format!("no sheet file {name}"));
    };
    let path = dir.join("sheets").join(format!("{}.json", hex(&sha256(&bytes))));
    if !path.is_file() {
        return Err(format!(
            "{name}: this sheet (as the file is now) is not exported for the Rust fight command; write it with: {}",
            sheet_command(dir, name)
        ));
    }
    read_fighter(&path)
}

fn load(dir: &Path, name: &str) -> Result<Fighter, String> {
    if name.ends_with(".json") {
        return load_sheet(dir, name);
    }
    let plain = plain(name);
    let mut path = dir.join(format!("{name}.json"));
    if plain && !path.is_file() {
        if let Some(known) = alias(dir, name).filter(|known| self::plain(known)) {
            path = dir.join(format!("{known}.json"));
        }
    }
    if !plain || !path.is_file() {
        // The index says why a fighter was not exported.
        return Err(match failed(dir, name) {
            Some(why) => format!("{name} was not exported: {why}"),
            None if dir.join("index.json").is_file() => format!(
                "unknown fighter {name:?}: no {} (names: new-path-fight --list; a sheet .json path needs \
                 python fight.py --export-fighters --sheet PATH)",
                path.display()
            ),
            None => format!(
                "no fighter files in {}: write them with python fight.py --export-fighters, or name the \
                 folder with --fighters DIR",
                dir.display()
            ),
        });
    }
    read_fighter(&path)
}

/// One exported fighter file.
fn read_fighter(path: &Path) -> Result<Fighter, String> {
    let v = read_json(path)?;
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
        translation_notes: Vec::new(),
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
fn add_rule(f: &mut Fighter, label: &str, mut rule: J, addition: &J) -> Result<(), String> {
    let name = card_name(&f.report)?;
    let card = f.report.get("card").ok_or("a fighter file has no card")?;
    if card.get("abilities").is_some_and(|a| a.has(label)) {
        return Err(format!("{name} already has an ability named {label}"));
    }
    let has_field = |rule: &J| {
        items(rule.get("effects")).iter().any(|e| e.get("stat").and_then(J::as_str) == Some("force_field"))
    };
    if has_field(&rule) && pairs(f.report.get("rules")).iter().any(|(_, old)| has_field(old)) {
        return Err(format!("{name} already has a force field. Equip one field per fight."));
    }
    let mut pools = J::Obj(pairs(card.get("pools")));
    let definition = |value: &J| {
        let mut fields = value.clone();
        remove(&mut fields, "current");
        to_value(&fields)
    };
    for (pool, spec) in pairs(addition.get("pools")) {
        if let Some(old) = pools.get(&pool) {
            if !py_eq(&definition(old), &definition(&spec)) {
                return Err(format!("{label} conflicts with the existing pool {pool}"));
            }
        } else {
            pools.set(&pool, spec);
        }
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
    if let Some(casting) = addition.get("casting") {
        mapping(&mut f.report, "castings").set(label, casting.clone());
    }
    let policy = first_or_last(
        items(f.report.get("card").and_then(|c| c.get("policy"))),
        &[label.to_string()],
        f.report.get("rules"),
    );
    let card = card_mut(&mut f.report)?;
    let abilities = merged(vec![(label.to_string(), rule)], pairs(card.get("abilities")));
    card.set("abilities", abilities);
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

/// The translated weapon uses the wielder's attack and Strength, as in
/// fight.graft and translated.weapon_rule.
fn translated_weapon(f: &mut Fighter, label: &str, weapon: &J) -> Result<J, String> {
    let name = card_name(&f.report)?;
    let card = f.report.get("card").ok_or("a fighter file has no card")?;
    let attack = pairs(f.report.get("rules")).iter().flat_map(|(_, r)| items(r.get("effects")))
        .filter(|e| e.get("op").and_then(J::as_str) == Some("profile"))
        .filter_map(|e| e.get("accuracy").and_then(J::py_int)).max()
        .unwrap_or_else(|| card.get("bab").and_then(J::py_int).unwrap_or(0));
    let strength = card.get("attributes").and_then(|a| a.get("str")).and_then(J::py_int);
    if strength.is_none() {
        f.left_out.push(format!("{label}: Strength bonus to damage ({name} has no Strength score)"));
    }
    let bonus = strength.map(|score| (score - 10).div_euclid(2)).unwrap_or(0);
    let factor = match weapon.get("strength") {
        Some(J::Num(value)) => value.as_f64().ok_or("invalid weapon Strength multiplier")?,
        None if weapon.get("ranged").is_some_and(J::truthy) => 0.0,
        None => 1.0,
        _ => return Err("invalid weapon Strength multiplier".to_string()),
    };
    let mut effect = J::Obj(pairs(Some(weapon)));
    for key in ["attack", "strength"] {
        remove(&mut effect, key);
    }
    effect.set("op", J::s("profile"));
    let accuracy = attack + weapon.get("attack").and_then(J::py_int).unwrap_or(0);
    let damage = weapon.get("bonus").and_then(J::py_int).unwrap_or(0) + (bonus as f64 * factor) as i128;
    effect.set("accuracy", J::int(i64::try_from(accuracy).map_err(|_| "translated weapon attack is out of range")?));
    effect.set("bonus", J::int(i64::try_from(damage).map_err(|_| "translated weapon damage is out of range")?));
    Ok(J::Obj(vec![("time".into(), J::s("main")), ("effects".into(), J::Arr(vec![effect]))]))
}

/// translated.equip_armour: replace the source AC component or the native
/// AP chassis. The export has already validated the translated armour payload.
fn translated_armour(f: &mut Fighter, label: &str, armour: &J) -> Result<(), String> {
    let name = card_name(&f.report)?;
    let card = card_mut(&mut f.report)?;
    if card.get("equipped_armour").is_some_and(J::truthy) {
        return Err(format!("{name} already has a translated armour suit"));
    }
    if pairs(card.get("forms")).iter().any(|(_, form)| form.has("ac")) {
        return Err(format!("{name}: armour contribution to form AC is unresolved"));
    }
    let new_points = armour.get("points").ok_or("no translated armour points")?;
    let points_at = |points: &J, location: &str| points.get(location).and_then(J::py_int);
    let number = |map: &J, key: &str| map.get(key).and_then(J::py_int);
    let body_points = points_at(new_points, "body").ok_or("no translated armour body points")?;
    let exact = |value: i128| i64::try_from(value).map(J::int).map_err(|_| "armour value is out of range".to_string());
    if let Some(old_armour) = card.get("armour").filter(|a| a.truthy()) {
        let old_points = old_armour.get("points").ok_or("no old armour points")?;
        let old_body = old_points.py_int().or_else(|| points_at(old_points, "body")).ok_or("no old armour body points")?;
        let dr = number(card, "dr").ok_or("invalid defender DR")?;
        let table = old_armour.get("table").cloned().unwrap_or_else(|| J::s("40k"));
        let mut fitted = J::Obj(vec![("primitive".into(),
            armour.get("primitive").cloned().ok_or("no translated primitive flag")?)]);
        if old_points.py_int().is_some() && ["head", "arms", "legs"].iter()
            .all(|location| points_at(new_points, location) == Some(body_points)) {
            fitted.set("points", exact(body_points)?);
        } else {
            fitted.set("points", new_points.clone());
            fitted.set("table", table);
        }
        card.set("dr", exact(dr + body_points - old_body)?);
        card.set("armour", fitted);
    } else {
        let missing = || format!("{name}: armour AC, check penalty, Dexterity and touch AC must be sourced");
        let old_bonus = number(card, "armor_bonus").ok_or_else(missing)?;
        let old_penalty = number(card, "armor_check_penalty").ok_or_else(missing)?;
        let dex = card.get("attributes").and_then(|a| number(a, "dex")).ok_or_else(missing)?;
        let touch = number(card, "touch").ok_or_else(missing)?;
        let old_ac = number(card, "ac").ok_or("invalid defender AC")?;
        let dexterity = (dex - 10).div_euclid(2);
        let old_dex = dexterity.min(number(card, "max_dex").unwrap_or(dexterity));
        let cap = match armour.get("max_dex") {
            Some(J::Null) => None,
            Some(cap) => Some(cap.py_int().filter(|n| *n >= 0).ok_or("invalid translated Max Dex")?),
            None => return Err("missing translated Max Dex".into()),
        };
        let new_dex = cap.map_or(dexterity, |n| dexterity.min(n));
        let change = new_dex - old_dex;
        let bonus = number(armour, "ac").ok_or("invalid translated armour bonus")?;
        let penalty = number(armour, "check_penalty").ok_or("invalid translated armour check penalty")?;
        card.set("ac", exact(old_ac + bonus - old_bonus + change)?);
        card.set("touch", exact(touch + change)?);
        if let Some(n) = cap {
            card.set("max_dex", exact(n)?);
        } else {
            remove(card, "max_dex");
        }
        card.set("armor_bonus", exact(bonus)?);
        let denied = number(card, "dex_denial_loss");
        if denied != Some(0) {
            let loss = denied.unwrap_or(old_dex) + change;
            if loss > 0 {
                card.set("dex_denial_loss", exact(loss)?);
            } else {
                remove(card, "dex_denial_loss");
            }
        }
        let proficiency = card.get("armor_proficiency");
        let training = |category: Option<&J>| -> Option<bool> {
            let field = category?.as_str()?;
            let record = proficiency?.get(field)?;
            match record.get("trained")? {
                J::Bool(trained) => Some(*trained),
                _ => None,
            }
        };
        let old_training = training(card.get("armor_category"));
        let new_training = training(armour.get("category")).or_else(|| (penalty == 0).then_some(true));
        let changed_nonproficiency = new_training.and_then(|trained| {
            if old_penalty != 0 && old_training.is_none() {
                return None;
            }
            let old_extra = if old_training == Some(false) { old_penalty } else { 0 };
            let new_extra = if trained { 0 } else { penalty };
            Some(new_extra - old_extra)
        });
        if let Some(change) = changed_nonproficiency.filter(|change| *change != 0) {
            card.set("armor_nonproficiency", exact(change)?);
        }
        if let Some(category) = armour.get("category") {
            card.set("armor_category", category.clone());
        }
        if let Some(skills) = card.get("skills") {
            let mut adjusted = J::Obj(Vec::new());
            for (skill, value) in pairs(Some(skills)) {
                let lower = skill.to_ascii_lowercase();
                let affected = ["balance", "climb", "escape artist", "hide", "jump", "move silently",
                                "sleight of hand", "tumble", "swim"].contains(&lower.as_str());
                let change = if affected {
                    Some((penalty - old_penalty) * if lower == "swim" { 2 } else { 1 })
                } else if ["open lock", "ride", "use rope"].contains(&lower.as_str()) {
                    changed_nonproficiency
                } else {
                    None
                };
                let value = if let Some(delta) = change {
                    let total = value.py_int().ok_or("invalid skill total")?;
                    exact(total + delta)?
                } else {
                    value
                };
                adjusted.set(&skill, value);
            }
            card.set("skills", adjusted);
        }
        card.set("armor_check_penalty", exact(penalty)?);
    }
    for (tag, changes) in pairs(armour.get("save_context")) {
        let contexts = mapping(card, "save_context");
        let modifiers = mapping(contexts, &tag);
        for (save, value) in pairs(Some(&changes)) {
            let added = value.py_int().ok_or("invalid armour contextual save modifier")?;
            modifiers.set(&save, exact(number(modifiers, &save).unwrap_or(0) + added)?);
        }
    }
    card.set("equipped_armour", J::s(label));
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
fn note_translation(f: &mut Fighter, label: &str, addition: &J) {
    if let Some(source) = addition.get("source").and_then(J::as_str) {
        f.translation_notes.push(source.to_string());
        f.left_out.extend(items(addition.get("omitted")).iter().filter_map(J::as_str)
            .map(|gap| format!("{label}: {gap}")));
    }
}

fn graft(dir: &Path, f: &mut Fighter, donor_name: &str) -> Result<(), String> {
    f.grafted = true;
    let path = dir.join("add").join(format!("{donor_name}.json"));
    let addition = if plain(donor_name) && path.is_file() { Some(read_json(&path)?) } else { None };
    if addition.is_none() && donor_name.starts_with("tr-") {
        if let Ok(index) = read_json(&dir.join("index.json")) {
            let prefix = format!("{donor_name}-from-");
            let variants: Vec<String> = keys(index.get("additions")).into_iter()
                .filter(|name| name.starts_with(&prefix)).collect();
            if !variants.is_empty() {
                return Err(format!("{donor_name} has multiple source entries; choose {}", variants.join(", ")));
            }
        }
    }
    let table = addition.as_ref().is_some_and(|a| a.has("table"));
    if table || donor_name.starts_with("table-") {
        // A table-resolved entry: on the card under `noncombat`; the GM applies it.
        let found = addition.as_ref().and_then(|a| Some((a.get("name")?.as_str()?, a.get("table")?, a.get("note")?.as_str()?)));
        let Some((label, item, note)) = found else {
            let want = donor_name.strip_prefix("table-").unwrap_or(donor_name);
            return Err(format!("no table-resolved Codex entry named {}", turn::python_repr(&json!(want))));
        };
        let name = card_name(&f.report)?;
        let card = card_mut(&mut f.report)?;
        let mut noncombat = J::Obj(pairs(card.get("noncombat")));
        if !donor_name.starts_with("table-") && noncombat.has(label) {
            return Err(format!("{name} already has a record named {label}"));
        }
        noncombat.set(label, item.clone());
        card.set("noncombat", noncombat);
        f.table_notes.push(format!("{name}{note}"));
        if let Some(a) = &addition {
            note_translation(f, label, a);
        }
        return Ok(());
    }
    if let Some(a) = &addition {
        if let Some(label) = a.get("name").and_then(J::as_str) {
            let rule = if let Some(weapon) = a.get("weapon") {
                Some(translated_weapon(f, label, weapon)?)
            } else {
                a.get("rule").cloned()
            };
            let armour = a.get("armour");
            if let Some(outfit) = armour {
                translated_armour(f, label, outfit)?;
            }
            if rule.is_some() || armour.is_some() {
                if let Some(rule) = rule {
                    add_rule(f, label, rule, a)?;
                } else {
                    let name = card_name(&f.report)?;
                    card_mut(&mut f.report)?.set("name", J::s(&format!("{name} with {label}")));
                }
                if let Some(side_rule) = a.get("side_rule").filter(|r| r.truthy()) {
                    add_rule(f, &format!("{label} (passive)"), side_rule.clone(), a)?;
                }
                note_translation(f, label, a);
                return Ok(());
            }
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
    translation_notes: Vec<String>,
}

fn refused(what: &str, why: &str) -> String {
    format!(
        "{what}: {why}. fight.py runs this fight on its Python reference; run python fight.py with the same names"
    )
}

/// fight.build: the opening state, and the effects left out for want of a ruling.
fn build(dir: &Path, side_a: &[String], side_b: &[String], seed: i64, gap: i64) -> Result<Opening, String> {
    let mut reports: Vec<J> = Vec::new();
    let mut people: Vec<J> = Vec::new();
    let mut ratified: Vec<J> = Vec::new();
    let mut seen: HashMap<String, usize> = HashMap::new();
    let mut notes = BTreeMap::new();
    let mut no_dodge = BTreeSet::new();
    let mut printed = String::new();
    let (mut left_out, mut table_notes) = (Vec::new(), Vec::new());
    let mut translation_notes = Vec::new();
    for (team, side, x) in [("a", side_a, 0i64), ("b", side_b, gap)] {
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
                translation_notes.extend(f.translation_notes);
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
                return Ok(Opening { printed, state, skipped, notes, no_dodge, left_out, table_notes, translation_notes });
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
        translation_notes: Vec::new(),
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
    let speed = turn::approach_speed(state, i);
    let near = gap - reach + 0.01;
    let travel = if speed < near { speed } else { near };
    let dest: Vec<Value> =
        (0..3).map(|c| json!(turn::round3(here[c] + (there[c] - here[c]) * travel / gap))).collect();
    let mut advance = Map::new();
    advance.insert("move".into(), Value::Array(dest));
    let mut strike = target.clone();
    strike.extend(advance.clone());
    let mut options = vec![strike, advance, Map::new()];
    let unit = &state["units"][i];
    let talented = unit["mods"].as_array().is_some_and(|mods| mods.iter().any(|m| {
        // fight.approach: Berserk Charge's accuracy or Brutal Charge's damage.
        (m["stat"] == "charge_accuracy" || m["stat"] == "charge_damage") && m["value"].as_i64().unwrap_or(0) > 0
    }));
    if talented && (10.0..=2.0 * speed).contains(&(gap - reach)) {
        let sheet = &sheets[i];
        if let Some(main) = sheet["card"]["policy"].as_array().and_then(|policy| {
            policy.iter().filter_map(Value::as_str)
                .find(|name| turn::charge_rule(&sheet["rules"][*name], unit))
        }).or_else(|| {
            sheet["rules"].as_object()?.iter()
                .find(|(_, rule)| turn::charge_rule(rule, unit)).map(|(name, _)| name.as_str())
        }) {
            let travel = (gap - reach + 1e-7).min(2.0 * speed);
            let end: Vec<Value> = (0..3).map(|c| json!(here[c] + (there[c] - here[c]) * travel / gap)).collect();
            target.insert("move".into(), Value::Array(end));
            target.insert("main".into(), json!(main));
            target.insert("charge".into(), json!(true));
            options.insert(0, target);
        }
    }
    Ok(options)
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
const DOT: [&str; 4] = ["actor", "dot", "source", "left"];
const FORCED: [&str; 3] = ["actor", "target", "origin"];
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
        Some("hit") => "after a hit",
        Some("parried") => "after a Parry",
        Some("opponent_end") => "at the opponent's turn end",
        Some("save") => "on a save",
        Some("targeted") => "when targeted",
        _ => return py_str(time.unwrap_or(&Value::Null)),
    };
    known.to_string()
}

/// combat_log.lasting.
fn lasting(rounds: Option<&Value>) -> String {
    let rounds = rounds.unwrap_or(&Value::Null);
    if rounds == "snap" {
        // 40K Fear: until a Willpower Test at the start of its Turn passes.
        return "until it snaps out of it".to_string();
    }
    if rounds == "fight" {
        return "for the fight".to_string();
    }
    let plural = if whole(rounds) == Some(1) { "" } else { "s" };
    format!("for {} round{plural}", py_str(rounds))
}

/// combat_log.critical_text: abilities 40K CRITICAL DAMAGE events, or None.
fn critical_text(ids: &[String], e: &Value) -> Option<String> {
    let m = e.as_object()?;
    let has = |k: &str| m.contains_key(k);
    let get = |k: &str| m.get(k);
    let who = if has("actor") { name(ids, get("actor")) } else { "None".to_string() };
    if has("critical_damage") {
        let ignored = if truthy(get("nightmare_ignored")) { " (ignored: The Stuff of Nightmares)" } else { "" };
        return Some(format!("{} takes Critical Damage {} ({}, {}): {}{ignored}", name(ids, get("target")),
                            text(e, "critical_damage"), text(e, "damage_type"), text(e, "location"),
                            text(e, "critical_effect")));
    }
    if has("critical_death") {
        return Some(format!("{who} dies of Critical Damage"));
    }
    if has("explodes_m") {
        let hit = if has("target") {
            format!(": {} is caught, {} Explosive, {} through armour", name(ids, get("target")), text(e, "rolled"),
                    text(e, "damage"))
        } else {
            ": no one in reach".to_string()
        };
        return Some(format!("{who} explodes (2d10 m blast: {} m){hit}", text(e, "explodes_m")));
    }
    if has("immobile") {
        return Some(format!("{who} cannot drive {}", lasting(get("immobile"))));
    }
    if has("speed_lost_m") {
        let tail = if truthy(get("speed_left")) { ")" } else { ", immobilised)" };
        return Some(format!("{who} loses {} m of Tactical Speed (speed {} ft{tail}", text(e, "speed_lost_m"),
                            text(e, "speed_left")));
    }
    if has("weapon_destroyed") {
        if get("weapon_destroyed").is_none_or(Value::is_null) {
            return Some(format!("{who} has no weapon left to lose"));
        }
        let cook = if has("cook_off") {
            format!("; ammo cooks off: {}, {} through armour", text(e, "cook_off"), text(e, "damage"))
        } else {
            String::new()
        };
        return Some(format!("{who} loses its {} (cook-off d100 {} vs 25{cook})", text(e, "weapon_destroyed"),
                            text(e, "cook_off_d100")));
    }
    if has("armour_lost") {
        return Some(format!("{who} loses {} armour on the {}", text(e, "armour_lost"), text(e, "location")));
    }
    if has("critical_stunned") {
        return Some(format!("{who} is Stunned {}", lasting(get("critical_stunned"))));
    }
    if has("knocked_back_m") {
        return Some(format!("{who} is thrown back {} m", text(e, "knocked_back_m")));
    }
    if has("knocked_prone") {
        return Some(format!("{who} is knocked prone"));
    }
    if has("drops_weapon") {
        return Some(format!("{who} drops its weapon"));
    }
    for (key, label) in [("arm_useless", "a useless weapon arm"), ("leg_useless", "a useless leg"),
                         ("speed_halved", "half speed"), ("blinded", "blinded"),
                         ("half_actions", "only Half Actions")] {
        if has(key) {
            return Some(format!("{who}: {label} {}", lasting(get(key))));
        }
    }
    if has("critical_characteristic") {
        let raw = get("critical_characteristic").unwrap_or(&Value::Null);
        let k = match raw.as_str() {
            Some("ws") => "WS".to_string(),
            Some("bs") => "BS".to_string(),
            Some("s") => "S".to_string(),
            Some("t") => "T".to_string(),
            Some("ag") => "Ag".to_string(),
            Some("int") => "Int".to_string(),
            Some("per") => "Per".to_string(),
            Some("wp") => "WP".to_string(),
            Some("fel") => "Fel".to_string(),
            _ => py_str(raw),
        };
        if has("lost") {
            return Some(format!("{who} loses {} {k}", text(e, "lost")));
        }
        if has("halved") {
            return Some(format!("{who}'s {k} is halved {}", lasting(get("halved"))));
        }
        return Some(format!("{who}'s {k} {} {}", signed(&e["changed"]), lasting(get("rounds"))));
    }
    if has("passes_through") {
        // abilities INCORPOREAL.
        let target = name(ids, get("target"));
        return Some(if e["passes_through"] == json!("insubstantial target") {
            format!("{who}'s blow passes through the insubstantial {target}")
        } else {
            format!("{who}, insubstantial, cannot touch the solid {target}")
        });
    }
    if matches!(e.get("phase").and_then(Value::as_str), Some("solid" | "insubstantial")) {
        // abilities PHASE.
        return Some(format!("{who} turns {} (Phase, a Half Action)", text(e, "phase")));
    }
    if has("khorne_ignores") {
        // abilities BLOOD FOR THE BLOOD GOD.
        return Some(format!("{who} ignores {} (Blood for the Blood God)", text(e, "khorne_ignores")));
    }
    if has("test_penalty") {
        let tests = match get("tests").and_then(Value::as_str) {
            Some("all") => "all".to_string(),
            Some("ws_bs") => "WS and BS".to_string(),
            Some("bs") => "BS".to_string(),
            _ => text(e, "tests"),
        };
        return Some(format!("{who} takes {} on {tests} tests {}", signed(&e["test_penalty"]), lasting(get("rounds"))));
    }
    if has("fatigue_gained") {
        return Some(format!("{who} gains {} Fatigue ({} in all)", text(e, "fatigue_gained"), text(e, "fatigue")));
    }
    if has("blood_loss") {
        return Some(format!("{who} suffers Blood Loss (10% chance of death each round)"));
    }
    if has("death_check") {
        let outcome = if truthy(get("dies")) { "dies" } else { "lives" };
        return Some(format!("{who} {}: d100 {} vs {}: {outcome}", text(e, "death_check"), text(e, "roll"),
                            text(e, "chance")));
    }
    if has("wound_check") {
        let hurt = if has("damage") { format!(": {} damage", text(e, "damage")) } else { ": nothing".to_string() };
        return Some(format!("{who} open wound: d100 {} vs {}{hurt}", text(e, "roll"), text(e, "wound_check")));
    }
    if has("battle_brother_fear") {
        let n = get("battle_brother_fear").and_then(Value::as_i64).unwrap_or(0);
        if n == 0 {
            return Some(format!("{who} no longer faces Fear"));
        }
        return Some(format!("{who} faces Fear {n}: {:+} on Willpower tests while it stands", -10 * n));
    }
    if e.get("reroll_miss") == Some(&json!(true)) {
        // abilities REROLL_MISSES.
        return Some(format!("{who} re-rolls the miss: d20 {} -> {}", text(e, "old_d20"), text(e, "d20")));
    }
    if has("pain_tokens") {
        // abilities POWER THROUGH PAIN.
        return Some(format!("{who} feeds on the pain: Pain Token {} of 8", text(e, "pain_tokens")));
    }
    if has("pain_fate") {
        return Some(format!("{who} spends 8 Pain Tokens on a Fate Point"));
    }
    if has("instinct") {
        // abilities INSTINCTIVE BEHAVIOUR.
        if truthy(get("synapse")) {
            return Some(format!("{who} is under Synapse control again"));
        }
        if truthy(get("flees")) {
            return Some(format!("{who} flees for shelter (Instinctive Behaviour: Lurk)"));
        }
        return Some(format!("{who} is Frenzied (Instinctive Behaviour: Feed)"));
    }
    if truthy(get("flees")) {
        return Some(format!("{who} flees the fight"));
    }
    if has("warp_banished") {
        return Some(format!(
            "{who} fails to hold its form: {} Damage casts it back into the warp",
            text(e, "warp_banished")
        ));
    }
    if has("warp_damage") {
        return Some(format!(
            "{who} loses its hold on reality: {} Damage, {} HP ({who} {} HP)",
            text(e, "warp_damage"),
            text(e, "damage"),
            text(e, "hp")
        ));
    }
    if has("fear_death") {
        return Some(format!("{who}'s heart stops: it dies of fright"));
    }
    if has("shock") {
        return Some(format!("{who} rolls {} on the Shock Table: {}", text(e, "shock"), text(e, "result")));
    }
    if has("shocked") {
        let what = match get("shocked").and_then(Value::as_str) {
            Some("no_actions") => "can take no actions",
            _ => "attacks the nearest creature of either side",
        };
        return Some(format!("{who} {what} {}", lasting(get("rounds"))));
    }
    if get("unconscious") == Some(&json!("catatonic")) {
        return Some(format!("{who} falls catatonic, out of the fight"));
    }
    if get("unconscious") == Some(&json!("fatigue")) {
        return Some(format!("{who} collapses unconscious ({} levels of Fatigue)", text(e, "fatigue")));
    }
    None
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
            let warp = if truthy(a.get("armour_bypassed")) { " (Warp Weapon)" } else { "" };
            bits.push(format!("{location}armour {}{warp}, DR {}", text(a, "points"), text(a, "dr")));
            if truthy(a.get("daemonic_toughness_bypassed")) {
                bits.push(format!("ignores {} Daemonic toughness", text(a, "daemonic_toughness_bypassed")));
            }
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
        if truthy(get("killing_blow")) {
            bits.push("Killing Blow: slain".to_string());
        }
        if truthy(get("deathblow")) {
            bits.push("Deathblow as it falls".to_string());
        }
        if !defended && truthy(get("dropped_dice")) {
            let dropped: Vec<String> = e["dropped_dice"].as_array().into_iter().flatten().map(py_str).collect();
            bits.push(format!("dropped die {}", dropped.join(", ")));
        }
        if !defended && truthy(get("extra_hits")) {
            // combat_log.line: more hits of the same weapon (abilities
            // EXTRA_HITS), each after DR.
            let hits: Vec<String> = e["extra_hits"].as_array().into_iter().flatten().map(|h| py_str(&h["damage"])).collect();
            let plural = if hits.len() > 1 { "s" } else { "" };
            bits.push(format!("{} extra hit{plural} ({} after DR)", hits.len(), hits.join(", ")));
        }
        if defended && has("dodged_hits") {
            // combat_log.line: abilities DODGE_BURST, the rest of the burst.
            let dodged = e["dodged_hits"].as_i64().unwrap_or(0);
            bits.push(format!("{dodged} hit{} dodged", if dodged > 1 { "s" } else { "" }));
            let landed: Vec<String> = e.get("extra_hits").and_then(Value::as_array).into_iter().flatten().map(|h| py_str(&h["damage"])).collect();
            if !landed.is_empty() {
                bits.push(format!(
                    "{} still hit ({} after DR); {} damage ({target} {} HP)",
                    landed.len(),
                    landed.join(", "),
                    text(e, "damage_dealt"),
                    text(e, "target_hp_after")
                ));
            }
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
    if has("force_field") {
        let outcome = if truthy(get("stopped")) { "stops the strike" } else { "lets the strike through" };
        let overload = if truthy(get("overloaded")) { " and overloads" } else { "" };
        return Some(format!(
            "{}'s force field rolls {} vs {}: {outcome}{overload}",
            name(ids, get("target")), py_str(&e["roll"]), py_str(&e["protection"]),
        ));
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
    if let Some(critical) = critical_text(ids, e) {
        return Some(critical);
    }
    if has("pinned_escaped") {
        // combat_log.line: abilities PINNED, free to act normally.
        return Some(format!("{} is no longer Pinned ({})", name(ids, get("actor")), text(e, "pinned_escaped")));
    }
    if has("focus_hit") && has("target") {
        // combat_log.line: a 40K hit without an attack roll meets armour.
        let place = if has("location") { format!(" to the {}", text(e, "location")) } else { String::new() };
        let armour = if has("points") { format!("armour {}, ", text(e, "points")) } else { String::new() };
        let dr = if has("dr") { text(e, "dr") } else { "0".to_string() };
        return Some(format!(
            "{} → {}: {} hit {}{place}, Pen {}; {armour}DR {dr}",
            name(ids, get("actor")),
            name(ids, get("target")),
            text(e, "kind"),
            text(e, "focus_hit"),
            text(e, "pen")
        ));
    }
    if has("power_field") && has("roll") {
        // combat_log.line: abilities POWER_FIELD, a parry with a power weapon.
        let verdict = if truthy(get("destroyed")) { "destroys" } else { "spares" };
        return Some(format!(
            "{}'s power field {verdict} {}'s {} (d100 {} vs 75)",
            name(ids, get("actor")),
            name(ids, get("target")),
            text(e, "power_field"),
            text(e, "roll")
        ));
    }
    if truthy(get("on_fire")) {
        // combat_log.line: abilities ON_FIRE, a burning creature's round.
        let mut bits = Vec::new();
        if has("fatigue") {
            bits.push(format!("Fatigue {}", text(e, "fatigue")));
        }
        if truthy(get("fights_on")) {
            bits.push("fights on in its enclosed armour".to_string());
        }
        let tail = if bits.is_empty() { String::new() } else { format!(": {}", bits.join(", ")) };
        return Some(format!("{} is on fire{tail}", name(ids, get("actor"))));
    }
    if has("tester") && get("kind").and_then(Value::as_str) == Some("fear")
        && matches!(get("result").and_then(Value::as_str), Some("immune" | "missing wp"))
    {
        // combat_log.line: a Fear test the creature does not roll.
        let why = if get("result").and_then(Value::as_str) == Some("immune") {
            "is immune to Fear"
        } else {
            "has no Willpower to test"
        };
        return Some(format!("{} faces Fear {}: {why}", name(ids, get("tester")), text(e, "fear")));
    }
    if has("tester") && has("dc") && has("save") && !has("target_number") {
        // combat_log.line: a 40K test taken as a d20 save (abilities TEST_SAVE).
        let kind = if truthy(get("kind")) { format!(" ({})", text(e, "kind")) } else { String::new() };
        let verdict = if get("result").and_then(Value::as_str) == Some("success") { "succeeds" } else { "fails" };
        return Some(format!(
            "{} takes the {}{kind} test as its {} save vs DC {}: {verdict}",
            name(ids, get("tester")),
            text(e, "test").to_uppercase(),
            text(e, "save"),
            text(e, "dc")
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
        let mut aura = if has("daemonic_presence") {
            format!(" (Daemonic Presence {})", text(e, "daemonic_presence"))
        } else {
            String::new()
        };
        if let Some(mob) = get("mob_rule").and_then(Value::as_i64) {
            aura.push_str(&format!(" (Mob Rule {mob:+})"));
        }
        if let Some(gas) = get("gas_protection").and_then(Value::as_i64) {
            aura.push_str(&format!(" (gas protection {gas:+})"));
        }
        let verdict = if get("result").and_then(Value::as_str) == Some("success") { "succeeds" } else { "fails" };
        return Some(format!("{head} {} vs {}{aura}{reroll}: {verdict}", text(e, "roll"), text(e, "target_number")));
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
    if has("charge") {
        return Some(format!(
            "{} charges {} ({} attack)",
            name(ids, get("actor")), text(e, "charge"), signed(&e["attack_bonus"]),
        ));
    }
    if has("fate_recovery") {
        return Some(format!(
            "{} spends 1 Fate point ({} left), rolls {}+{} Wounds to recover, and removes {} fatigue",
            name(ids, get("actor")), text(e, "fate_left"), text(e, "wounds_roll"),
            text(e, "toughness_bonus"), text(e, "fatigue_removed"),
        ));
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
        let verdict = match get("resisted").and_then(Value::as_bool) {
            Some(true) => ": resisted",
            Some(false) => ": overcome",
            None => "",
        };
        return Some(format!(
            "Spell resistance {}: caster level check {}+{}{pen}{verdict}",
            text(e, "sr"),
            text(e, "roll"),
            text(e, "cl")
        ));
    }
    if has("temp_hp_absorbed") {
        return Some(format!(
            "{}'s temporary hit points absorb {} damage",
            name(ids, get("actor")),
            text(e, "temp_hp_absorbed")
        ));
    }
    // kernel_bridge._events_like: a spell resistance record keeps its own key order.
    // abilities.Turn.dot_tick: a damage-over-time tick in the reference's order.
    let order = if has("spell") && has("roll") {
        like(m, &SPELL)
    } else if has("dot") && has("source") {
        like(m, &DOT)
    } else if has("origin") && ["critical_knockback", "thunder_push", "telekinetic_knockback"].iter().any(|k| has(k)) {
        // roster.Turn.displace_ground: actor, target, origin, then the push.
        like(m, &FORCED)
    } else {
        m.keys().collect()
    };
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
        let mut reasons = Vec::new();
        let plans = match planner {
            Planner::Approach => approach(&state, &sheets, &order)?,
            Planner::Pit => pit_choose(&state, &sheets, &order, PIT_MODE, disarmed)?,
        };
        for plan in plans {
            let reply = turn::run(state.clone(), Rc::clone(&sheets), plan, true, order.clone());
            if let Some(why) = reply.get("unsupported") {
                return Err(refused("the kernel refused this fight", &py_str(why)));
            }
            match reply.get("rejected") {
                Some(reason) => reasons.push(py_str(reason)),
                None => {
                    accepted = Some(reply);
                    break;
                }
            }
        }
        let Some(mut reply) = accepted else {
            return Err(all_rejected(&reasons));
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
    Ok(Outcome { lines, winner: winner(&state) })
}

/// combat_log.Rejected's message: a turn with no legal declaration, each
/// rule's reason once, in the order the declarations were tried.
fn all_rejected(reasons: &[String]) -> String {
    let mut once: Vec<&str> = Vec::new();
    for reason in reasons {
        if !once.contains(&reason.as_str()) {
            once.push(reason);
        }
    }
    format!("every declaration was rejected: {}", once.join("; "))
}

/// fight.winner.
fn winner(state: &Value) -> String {
    match state["winner"].as_str() {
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
    }
}

// ------------------------------------------------------------ SHA-256, json.dumps

fn sha256(data: &[u8]) -> [u8; 32] {
    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98,
        0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786,
        0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8,
        0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
        0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819,
        0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a,
        0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7,
        0xc67178f2,
    ];
    let mut h: [u32; 8] =
        [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
    let mut message = data.to_vec();
    message.push(0x80);
    while message.len() % 64 != 56 {
        message.push(0);
    }
    message.extend_from_slice(&((data.len() as u64) * 8).to_be_bytes());
    for block in message.chunks_exact(64) {
        let mut w = [0u32; 64];
        for (k, word) in block.chunks_exact(4).enumerate() {
            w[k] = u32::from_be_bytes([word[0], word[1], word[2], word[3]]);
        }
        for k in 16..64 {
            let s0 = w[k - 15].rotate_right(7) ^ w[k - 15].rotate_right(18) ^ (w[k - 15] >> 3);
            let s1 = w[k - 2].rotate_right(17) ^ w[k - 2].rotate_right(19) ^ (w[k - 2] >> 10);
            w[k] = w[k - 16].wrapping_add(s0).wrapping_add(w[k - 7]).wrapping_add(s1);
        }
        let mut v = h;
        for k in 0..64 {
            let s1 = v[4].rotate_right(6) ^ v[4].rotate_right(11) ^ v[4].rotate_right(25);
            let ch = (v[4] & v[5]) ^ (!v[4] & v[6]);
            let t1 = v[7].wrapping_add(s1).wrapping_add(ch).wrapping_add(K[k]).wrapping_add(w[k]);
            let s0 = v[0].rotate_right(2) ^ v[0].rotate_right(13) ^ v[0].rotate_right(22);
            let maj = (v[0] & v[1]) ^ (v[0] & v[2]) ^ (v[1] & v[2]);
            let t2 = s0.wrapping_add(maj);
            v = [t1.wrapping_add(t2), v[0], v[1], v[2], v[3].wrapping_add(t1), v[4], v[5], v[6]];
        }
        for k in 0..8 {
            h[k] = h[k].wrapping_add(v[k]);
        }
    }
    let mut out = [0u8; 32];
    for (k, word) in h.iter().enumerate() {
        out[4 * k..4 * k + 4].copy_from_slice(&word.to_be_bytes());
    }
    out
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

/// A string as `json.dumps` writes it (`ascii`: its default ensure_ascii).
fn json_str(s: &str, ascii: bool, out: &mut String) {
    out.push('"');
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{8}' => out.push_str("\\b"),
            '\u{c}' => out.push_str("\\f"),
            c if (c as u32) < 0x20 || (ascii && (c as u32) >= 0x7f) => {
                let mut units = [0u16; 2];
                for unit in c.encode_utf16(&mut units) {
                    out.push_str(&format!("\\u{unit:04x}"));
                }
            }
            c => out.push(c),
        }
    }
    out.push('"');
}

/// `json.dumps(v, sort_keys=True)` (a Value's mappings are sorted already),
/// with ensure_ascii as `ascii` and `separators=(",", ":")` when `compact`.
/// The top mapping's keys come in `order` first when one is given (a
/// declaration keeps the order it was built in).
fn json_text(v: &Value, ascii: bool, compact: bool, order: &[&str], out: &mut String) {
    let (comma, colon) = if compact { (",", ":") } else { (", ", ": ") };
    match v {
        Value::Null => out.push_str("null"),
        Value::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
        Value::Number(n) if n.is_f64() => out.push_str(&turn::python_repr(v)),
        Value::Number(n) => out.push_str(&n.to_string()),
        Value::String(s) => json_str(s, ascii, out),
        Value::Array(a) => {
            out.push('[');
            for (k, x) in a.iter().enumerate() {
                if k > 0 {
                    out.push_str(comma);
                }
                json_text(x, ascii, compact, &[], out);
            }
            out.push(']');
        }
        Value::Object(m) => {
            out.push('{');
            for (k, key) in like(m, order).into_iter().enumerate() {
                if k > 0 {
                    out.push_str(comma);
                }
                json_str(key, ascii, out);
                out.push_str(colon);
                json_text(&m[key], ascii, compact, &[], out);
            }
            out.push('}');
        }
    }
}

fn json_line(v: &Value, ascii: bool, order: &[&str]) -> String {
    let mut out = String::new();
    json_text(v, ascii, false, order, &mut out);
    out
}

/// Raw input-file metadata on compiled sheets (combat_log.PROVENANCE).
const PROVENANCE: [&str; 4] = ["inputs", "catalog_inputs", "overlay_input", "layout_input"];

/// combat_log.digest: the SHA-256 of the canonical JSON of the executable
/// state (no tape, cursor or raw file hashes). `state` holds no sheets.
fn digest(state: &Value, sheets: &Value) -> String {
    let mut text = String::from("{");
    let mut keys: Vec<&str> = state
        .as_object()
        .into_iter()
        .flatten()
        .map(|(k, _)| k.as_str())
        .filter(|k| !matches!(*k, "tape" | "cursor" | "sheets"))
        .collect();
    if !sheets.is_null() {
        keys.push("sheets");
    }
    keys.sort_unstable();
    for (n, key) in keys.into_iter().enumerate() {
        if n > 0 {
            text.push(',');
        }
        json_str(key, true, &mut text);
        text.push(':');
        if key != "sheets" {
            json_text(&state[key], true, true, &[], &mut text);
            continue;
        }
        text.push('[');
        for (k, sheet) in sheets.as_array().into_iter().flatten().enumerate() {
            if k > 0 {
                text.push(',');
            }
            match sheet.as_object() {
                Some(m) => {
                    text.push('{');
                    for (j, (field, x)) in m.iter().filter(|(f, _)| !PROVENANCE.contains(&f.as_str())).enumerate() {
                        if j > 0 {
                            text.push(',');
                        }
                        json_str(field, true, &mut text);
                        text.push(':');
                        json_text(x, true, true, &[], &mut text);
                    }
                    text.push('}');
                }
                None => json_text(sheet, true, true, &[], &mut text),
            }
        }
        text.push(']');
    }
    text.push('}');
    hex(&sha256(text.as_bytes()))
}

// ------------------------------------------------------------ kernel_bridge key order

/// The order of mapping keys Python holds a state in. The kernel's maps are
/// sorted; `kernel_bridge.turn` gives every checkpoint and returned state
/// the order of the state it was sent (`_like`), extended with the order
/// roster.py creates new records in (`_reference`). combat_log lists the
/// changed paths of a turn in that order.
#[derive(Clone)]
enum T {
    /// No order of its own: the kernel's.
    Leaf,
    Obj(Vec<(String, T)>),
    /// The first entries, then the last template at every later index
    /// (kernel_bridge._Every and _Then).
    List(Vec<T>, Option<Box<T>>),
}

static LEAF: T = T::Leaf;
const TIMELINE: [&str; 5] = ["order", "pending", "round", "ready", "opened"];
const SUMMON: [&str; 6] = ["by", "state", "rule", "from", "duration", "until"];
const ACTIVITY: [&str; 7] = ["index", "feet", "speed", "combat", "speaking", "physical", "silent"];
const MOD: [&str; 6] = ["stat", "value", "group", "until", "expiry", "bonus"];
const ONGOING: [&str; 3] = ["name", "target", "left"];

impl T {
    /// `dict.fromkeys(names)`.
    fn keys(names: &[&str]) -> T {
        T::Obj(names.iter().map(|k| (k.to_string(), T::Leaf)).collect())
    }

    fn every(names: &[&str]) -> T {
        T::List(Vec::new(), Some(Box::new(T::keys(names))))
    }

    /// The order of a state as Python built it (the kernel never writes the static keys).
    fn of(j: &J) -> T {
        match j {
            J::Obj(m) => T::Obj(m.iter().map(|(k, x)| (k.clone(), T::of(x))).collect()),
            J::Arr(v) => T::List(v.iter().map(T::of).collect(), None),
            _ => T::Leaf,
        }
    }

    fn child(&self, k: &str) -> &T {
        match self {
            T::Obj(m) => m.iter().find(|(key, _)| key == k).map_or(&LEAF, |(_, x)| x),
            _ => &LEAF,
        }
    }

    fn at(&self, i: usize) -> &T {
        match self {
            T::List(head, rest) => head.get(i).or(rest.as_deref()).unwrap_or(&LEAF),
            _ => &LEAF,
        }
    }
}

/// `d[k] = v`.
fn put(m: &mut Vec<(String, T)>, k: &str, v: T) {
    match m.iter_mut().find(|(key, _)| key == k) {
        Some(slot) => slot.1 = v,
        None => m.push((k.to_string(), v)),
    }
}

fn keyed(m: &[(String, T)], k: &str) -> bool {
    m.iter().any(|(key, _)| key == k)
}

/// A kernel mapping's keys in `reference`'s order, new keys last (kernel_bridge._like).
fn ordered<'a>(m: &'a Map<String, Value>, reference: &T) -> Vec<&'a String> {
    let T::Obj(r) = reference else {
        return m.keys().collect();
    };
    let mut out: Vec<&String> = r.iter().filter_map(|(k, _)| m.get_key_value(k).map(|(key, _)| key)).collect();
    out.extend(m.keys().filter(|k| !keyed(r, k)));
    out
}

/// The order of `kernel_bridge._like(value, reference)`.
fn shape(v: &Value, reference: &T) -> T {
    match v {
        Value::Object(m) => {
            T::Obj(ordered(m, reference).into_iter().map(|k| (k.clone(), shape(&m[k], reference.child(k)))).collect())
        }
        Value::Array(a) => T::List(a.iter().enumerate().map(|(i, x)| shape(x, reference.at(i))).collect(), None),
        _ => T::Leaf,
    }
}

/// kernel_bridge._unit_reference: a unit's key order after a turn.
fn unit_reference(u: &T, data: &Value, added: Option<&[String]>, first: bool, last: bool) -> T {
    let (T::Obj(u), Some(data)) = (u, data.as_object()) else {
        return u.clone();
    };
    let mut m = u.clone();
    if data.get("mods").is_some_and(Value::is_array) {
        put(&mut m, "mods", T::every(&MOD));
    }
    if first && !keyed(&m, "entangled") {
        m.push(("entangled".into(), T::Leaf));
    } else if last && keyed(&m, "entangled") {
        m.retain(|(k, _)| k != "entangled");
        m.push(("entangled".into(), T::Leaf));
    }
    if added.is_some() {
        m.retain(|(k, _)| k != "ongoing");
    }
    // roster.Turn.bind creates dreams, then dream.
    for k in ["dreams", "dream"] {
        if !keyed(&m, k) {
            m.push((k.into(), T::Leaf));
        }
    }
    for k in added.into_iter().flatten() {
        if !keyed(&m, k) {
            m.push((k.clone(), T::Leaf));
        }
    }
    put(&mut m, "ongoing", T::every(&ONGOING));
    T::Obj(m)
}

/// kernel_bridge._reference: the order of the state a turn was sent,
/// extended with templates for the records the turn may add. `started` is
/// the kernel's record of the turn-start effects.
fn reference(order: &T, state: &Value, started: Option<&Value>, first: &[usize], last: &[usize]) -> T {
    let T::Obj(top) = order else {
        return order.clone();
    };
    let ids: Vec<&str> =
        state["actors"].as_array().into_iter().flatten().filter_map(|x| x.get("id")?.as_str()).collect();
    // The approach planner never declares a Ready: every held record is the reference's.
    let each = |template: &[&str], field: &str| {
        let mut m: Vec<(String, T)> = Vec::new();
        for id in &ids {
            put(&mut m, id, T::keys(template));
        }
        if truthy(state.get(field)) {
            if let T::Obj(mine) = order.child(field) {
                for (k, x) in mine {
                    put(&mut m, k, x.clone());
                }
            }
        }
        T::Obj(m)
    };
    let mut out = top.clone();
    let timeline = if truthy(state.get("timeline")) { order.child("timeline").clone() } else { T::keys(&TIMELINE) };
    put(&mut out, "timeline", timeline);
    put(&mut out, "held", each(&READY, "held"));
    put(&mut out, "activity", each(&ACTIVITY, "activity"));
    if state.get("summons").is_some_and(Value::is_object) {
        let names = match order.child("summons") {
            T::Obj(m) => m.iter().map(|(k, _)| (k.clone(), T::keys(&SUMMON))).collect(),
            _ => Vec::new(),
        };
        put(&mut out, "summons", T::Obj(names));
    }
    if let Some(units) = state.get("units").and_then(Value::as_array) {
        let actor = started.and_then(|s| s.get("actor")).and_then(Value::as_u64);
        let added: Vec<String> = started
            .and_then(|s| s.get("added"))
            .and_then(Value::as_array)
            .into_iter()
            .flatten()
            .filter_map(Value::as_str)
            .map(String::from)
            .collect();
        let units = units
            .iter()
            .enumerate()
            .map(|(k, u)| {
                let mine = (actor == Some(k as u64)).then_some(added.as_slice());
                unit_reference(order.child("units").at(k), u, mine, first.contains(&k), last.contains(&k))
            })
            .collect();
        put(&mut out, "units", T::List(units, None));
    }
    // roster.Turn.begin_effects appends a field's zone. A scene without
    // zones gains the key mid-turn: after the turn-start timeline and held
    // actions, before the activity record_activity adds at the turn's end.
    let zone = |head: Vec<T>| T::List(head, Some(Box::new(T::keys(&ZONE))));
    match state.get("zones") {
        Some(Value::Array(_)) => {
            let head = match order.child("zones") {
                T::List(head, _) => head.clone(),
                _ => Vec::new(),
            };
            put(&mut out, "zones", zone(head));
        }
        Some(_) => {}
        None => {
            let at = if state.get("activity").is_some() {
                out.len()
            } else {
                out.iter().position(|(k, _)| k == "activity").unwrap_or(out.len())
            };
            out.insert(at, ("zones".into(), zone(Vec::new())));
        }
    }
    T::Obj(out)
}

/// The order `kernel_bridge.turn` gives a checkpoint: event_trace snapshots the units last.
fn snapshot(reference: T) -> T {
    let T::Obj(mut m) = reference else {
        return reference;
    };
    let units = match m.iter().position(|(k, _)| k == "units") {
        Some(at) => m.remove(at),
        None => ("units".into(), T::Leaf),
    };
    m.push(units);
    T::Obj(m)
}

// ------------------------------------------------------------ combat_log.changes, in order

/// A leaf of a flattened checkpoint: a value, or a modifier's text.
#[derive(Clone)]
enum Lv {
    V(Value),
    T(String),
}

fn lv_eq(a: &Lv, b: &Lv) -> bool {
    match (a, b) {
        (Lv::V(x), Lv::V(y)) => py_eq(x, y),
        (Lv::T(x), Lv::T(y)) => x == y,
        (Lv::T(x), Lv::V(Value::String(y))) | (Lv::V(Value::String(y)), Lv::T(x)) => x == y,
        _ => false,
    }
}

/// `str(x)` of one side of a change (None when the path was absent).
fn lv_str(x: &Option<Lv>) -> String {
    match x {
        None => "None".into(),
        Some(Lv::V(v)) => py_str(v),
        Some(Lv::T(s)) => s.clone(),
    }
}

fn lv_repr(x: &Option<Lv>) -> String {
    match x {
        None => "None".into(),
        Some(Lv::V(v)) => turn::python_repr(v),
        Some(Lv::T(s)) => turn::python_repr(&json!(s)),
    }
}

/// combat_log.flatten of one checkpoint state, in Python's key order.
#[derive(Default)]
struct Flat {
    leaves: Vec<(Vec<Seg>, Lv)>,
    index: HashMap<Vec<Seg>, usize>,
}

impl Flat {
    fn put(&mut self, path: &[Seg], v: Lv) {
        match self.index.get(path) {
            Some(&at) => self.leaves[at].1 = v,
            None => {
                self.index.insert(path.to_vec(), self.leaves.len());
                self.leaves.push((path.to_vec(), v));
            }
        }
    }

    fn get(&self, path: &[Seg]) -> Option<&Lv> {
        self.index.get(path).map(|&at| &self.leaves[at].1)
    }

    fn of(state: &Value, order: &T) -> Flat {
        let mut out = Flat::default();
        if let Some(m) = state.as_object() {
            for k in ordered(m, order) {
                if !QUIET.contains(&k.as_str()) {
                    let mut path = vec![Seg::K(k.clone())];
                    out.walk(&m[k], order.child(k), &mut path);
                }
            }
        }
        out
    }

    fn walk(&mut self, v: &Value, order: &T, path: &mut Vec<Seg>) {
        match v {
            Value::Object(m) => {
                for k in ordered(m, order) {
                    path.push(Seg::K(k.clone()));
                    self.walk(&m[k], order.child(k), path);
                    path.pop();
                }
            }
            Value::Array(a) if a.iter().any(|x| x.is_object() || x.is_array()) => {
                if a.iter().all(|x| x.get("group").is_some()) {
                    // Modifier lists: one leaf per entry, keyed by group, not position.
                    let mut seen: Vec<(&Value, usize)> = Vec::new();
                    for (i, x) in a.iter().enumerate() {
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
                            self.put(path, Lv::T(mod_line(m, order.at(i))));
                        }
                        path.pop();
                    }
                } else {
                    for (k, x) in a.iter().enumerate() {
                        path.push(Seg::I(k));
                        self.walk(x, order.at(k), path);
                        path.pop();
                    }
                }
            }
            _ => self.put(path, Lv::V(v.clone())),
        }
    }
}

/// combat_log.mod_text, the modifier's keys in Python's order.
fn mod_line(m: &Map<String, Value>, order: &T) -> String {
    let stat = py_str(m.get("stat").unwrap_or(&Value::Null));
    let value = m.get("value").unwrap_or(&Value::Null);
    let mut out = match whole(value) {
        Some(n) => format!("{stat} {n:+}"),
        None => format!("{stat} {}", py_str(value)),
    };
    for k in ordered(m, order) {
        if !matches!(k.as_str(), "group" | "stat" | "value") {
            out.push_str(&format!(" {k}={}", py_str(&m[k])));
        }
    }
    out
}

/// (label, before, after) of one changed path.
type Change = (String, Option<Lv>, Option<Lv>);

/// combat_log.changes: the changed paths, the earlier state's first.
fn changes(before: &Flat, after: &Flat, ids: &[String]) -> Vec<Change> {
    let mut out: Vec<Change> = Vec::new();
    let mut note = |path: &[Seg], a: Option<&Lv>, b: Option<&Lv>| {
        let name = label(path, ids);
        match out.iter_mut().find(|c| c.0 == name) {
            Some(c) => (c.1, c.2) = (a.cloned(), b.cloned()),
            None => out.push((name, a.cloned(), b.cloned())),
        }
    };
    for (path, a) in &before.leaves {
        let b = after.get(path);
        if !b.is_some_and(|b| lv_eq(a, b)) {
            note(path, Some(a), b);
        }
    }
    for (path, b) in &after.leaves {
        if before.get(path).is_none() {
            note(path, None, Some(b));
        }
    }
    out
}

/// combat_log.merge.
fn merge(into: &mut Vec<Change>, more: &[Change]) {
    for (key, a, b) in more {
        match into.iter_mut().find(|c| c.0 == *key) {
            Some(c) => c.2 = b.clone(),
            None => into.push((key.clone(), a.clone(), b.clone())),
        }
    }
}

/// combat_log.visible.
fn shown(change: &[Change]) -> Vec<&Change> {
    change.iter().filter(|c| !BOOKKEEPING.contains(&c.0.rsplit('.').next().unwrap_or(""))).collect()
}

// ------------------------------------------------------------ combat_log.markdown

/// One record of a turn (combat_log.attempt's entry).
struct Step<'a> {
    cursor: usize,
    dice: &'a [Value],
    changes: Vec<Change>,
    event: Option<&'a Value>,
}

/// One readable action of a turn (combat_log.actions' entry).
struct Action<'a> {
    text: String,
    ability: Option<&'a Value>,
    records: Vec<&'a Value>,
    /// (position on the tape, the die face record)
    dice: Vec<(usize, &'a Value)>,
    changes: Vec<Change>,
    decision: Option<&'a Value>,
}

/// combat_log.actions, with everything the breakdown prints.
fn breakdown<'a>(ids: &[String], steps: &[Step<'a>]) -> Vec<Action<'a>> {
    let mut out: Vec<Action<'a>> = Vec::new();
    let mut dice: Vec<(usize, &'a Value)> = Vec::new();
    let mut change: Vec<Change> = Vec::new();
    let mut decision: Option<&'a Value> = None;
    let mut bound: Option<(String, String)> = None;
    for step in steps {
        let e = step.event;
        dice.extend(step.dice.iter().enumerate().map(|(k, f)| (step.cursor + k, f)));
        merge(&mut change, &step.changes);
        if e.is_some_and(|e| e.get("decision").is_some()) {
            decision = e;
            continue;
        }
        if let Some(target) = e.and_then(|e| e.get("target_id")) {
            bound = Some((name(ids, e.and_then(|e| e.get("actor"))), py_str(target)));
        }
        let text = e.and_then(|e| line(ids, e, bound.as_ref()));
        if text.is_none() && e.is_some() {
            continue;
        }
        if let (Some(e), Some(last)) = (e, out.last_mut()) {
            let joins = e.get("effect").and_then(Value::as_str) == Some("profile")
                || (e.get("effect").is_some()
                    && e.get("target").is_some()
                    && last.ability.is_some_and(|ability| {
                        py_eq(ability.get("actor").unwrap_or(&Value::Null), e.get("actor").unwrap_or(&Value::Null))
                    }));
            if joins {
                if e.get("effect").and_then(Value::as_str) != Some("profile") {
                    // An effect record joins the ability that caused it.
                    last.text.push_str(&format!(
                        " → {}: {} {}",
                        name(ids, e.get("target")),
                        self::text(e, "effect"),
                        self::text(e, "value")
                    ));
                }
                last.records.push(e);
                last.dice.append(&mut dice);
                merge(&mut last.changes, &change);
                change.clear();
                continue;
            }
        }
        let (Some(text), Some(e)) = (text, e) else {
            // End of turn with nothing left to show.
            if !dice.is_empty() || !shown(&change).is_empty() {
                out.push(Action {
                    text: "End of turn".into(),
                    ability: None,
                    records: Vec::new(),
                    dice: std::mem::take(&mut dice),
                    changes: std::mem::take(&mut change),
                    decision: None,
                });
            }
            break;
        };
        out.push(Action {
            text,
            ability: e.get("ability").map(|_| e),
            records: vec![e],
            dice: std::mem::take(&mut dice),
            changes: std::mem::take(&mut change),
            decision: decision.take(),
        });
    }
    out
}

/// `a - b` of two JSON numbers.
fn sub(a: &Value, b: &Value) -> Value {
    match (whole(a), whole(b)) {
        (Some(x), Some(y)) => json!((x - y) as i64),
        _ => json!(a.as_f64().unwrap_or(0.0) - b.as_f64().unwrap_or(0.0)),
    }
}

/// `", ".join(f"{k} {v}" ...)` of an ability record's cost.
fn cost_text(e: &Value) -> String {
    match e.get("cost") {
        Some(Value::Object(c)) => c.iter().map(|(k, v)| format!("{k} {}", py_str(v))).collect::<Vec<_>>().join(", "),
        _ => String::new(),
    }
}

/// The names a fighter's choice record lists its refused choices in:
/// its card's policy, else its sheet's rule order (kernel_bridge._decision_like).
fn policy(sheets: Option<&J>, actor: Option<&Value>) -> Vec<String> {
    let sheet = match (sheets, actor.and_then(whole)) {
        (Some(J::Arr(sheets)), Some(k)) if k >= 0 => sheets.get(k as usize),
        _ => None,
    };
    let card = sheet.and_then(|x| x.get("card")).filter(|c| matches!(c, J::Obj(_)));
    match card.and_then(|c| c.get("policy")) {
        Some(J::Arr(names)) => names.iter().filter_map(J::as_str).map(String::from).collect(),
        Some(_) => Vec::new(),
        None => match sheet.and_then(|x| x.get("rules")) {
            Some(J::Obj(rules)) => rules.iter().map(|(k, _)| k.clone()).collect(),
            _ => Vec::new(),
        },
    }
}

/// combat_log.details: the breakdown rows of one action.
fn details(action: &Action, sheets: Option<&J>) -> Vec<String> {
    let mut rows = Vec::new();
    if !action.dice.is_empty() {
        let faces: Vec<String> =
            action.dice.iter().map(|(c, f)| format!("d{}={} (#{c})", py_str(&f[0]), py_str(&f[1]))).collect();
        rows.push(format!("- Dice drawn since the previous line: {}", faces.join(", ")));
    }
    for e in &action.records {
        let get = |k: &str| e.get(k);
        if get("attacker").is_some() {
            let mut row = format!(
                "- To hit: d20 {} {} = {} against AC {}",
                text(e, "d20_raw"),
                signed(&e["to_hit_mod"]),
                text(e, "d20_total"),
                text(e, "target_ac")
            );
            if let Some(first) = get("initial_d20").filter(|x| !x.is_null() && !py_eq(x, &e["d20_raw"])) {
                row.push_str(&format!(" (first d20 {})", py_str(first)));
            }
            if truthy(get("threatened")) {
                let modifier = get("confirm_modifier").filter(|x| truthy(Some(x))).cloned().unwrap_or(json!(0));
                row.push_str(&format!(
                    "; threat, confirmation {}{} = {}",
                    text(e, "confirm_raw"),
                    signed(&modifier),
                    text(e, "confirm_total")
                ));
            }
            rows.push(row);
            if truthy(get("defense_options")) {
                rows.push(format!("- Defenses available: {}", field_text("defense_options", &e["defense_options"])));
            }
            if truthy(get("defense_rolled")) {
                rows.push(format!("- Active defense: {}", text(e, "defense_note")));
            }
            if get("dmg_rolls").is_some_and(|x| !x.is_null()) && !truthy(get("defended")) && truthy(get("hit_chassis")) {
                let rolled =
                    e["dmg_rolls"].as_array().into_iter().flatten().fold(json!(0), |total, x| add(&total, x));
                let raw = get("raw_damage_before_dr").filter(|x| truthy(Some(x))).cloned().unwrap_or(json!(0));
                let source = if truthy(get("multiplier_source")) {
                    format!(" ({})", text(e, "multiplier_source"))
                } else {
                    String::new()
                };
                rows.push(format!(
                    "- Damage: dice {} = {}, flat {} → {} before DR; DR {} leaves {}; ×{}{source} = {}",
                    text(e, "dmg_rolls"),
                    py_str(&rolled),
                    signed(&sub(&raw, &rolled)),
                    text(e, "raw_damage_before_dr"),
                    text(e, "dr_applied"),
                    text(e, "damage_after_dr"),
                    text(e, "multiplier"),
                    text(e, "damage_dealt")
                ));
            }
            let divisor = get("armor_divisor").filter(|d| !d.is_null());
            if truthy(get("dr_overcome")) || divisor.is_some() {
                // abilities DR_BYPASS: DR the strike's properties overcome and
                // a GURPS armor divisor.
                let mut parts: Vec<String> = e["dr_overcome"]
                    .as_array()
                    .into_iter()
                    .flatten()
                    .map(|x| format!("overcomes DR {}/{}", text(x, "dr"), text(x, "bypass")))
                    .collect();
                if let Some(divisor) = divisor {
                    parts.push(format!("armor divisor ({})", py_str(divisor)));
                }
                rows.push(format!("- DR bypass: {}", parts.join("; ")));
            }
            if truthy(get("aligned_dice")) {
                // abilities ALIGNED_DICE: extra dice against an alignment, before DR.
                let extra = get("extra_weapon_damage").filter(|x| truthy(Some(x))).unwrap_or(&Value::Null);
                let parts: Vec<String> = e["aligned_dice"]
                    .as_array()
                    .into_iter()
                    .flatten()
                    .map(|a| {
                        let names: Vec<String> = a["alignments"].as_array().into_iter().flatten().map(py_str).collect();
                        format!("+{} against {} = {}", text(a, "value"), names.join("/"), text(a, "raw"))
                    })
                    .collect();
                rows.push(format!(
                    "- Aligned dice: {}; {} extra, {} after the DR left",
                    parts.join(", "),
                    text(extra, "raw"),
                    text(extra, "applied")
                ));
            }
            if truthy(get("extra_dice")) {
                // abilities EXTRA_DICE: untyped extra dice, before DR.
                let extra = get("extra_weapon_damage").filter(|x| truthy(Some(x))).unwrap_or(&Value::Null);
                let parts: Vec<String> = e["extra_dice"]
                    .as_array()
                    .into_iter()
                    .flatten()
                    .map(|d| format!("+{} = {}", text(d, "value"), text(d, "raw")))
                    .collect();
                let heals = if truthy(get("drained")) {
                    format!("; the wielder heals {}", text(e, "drained"))
                } else {
                    String::new()
                };
                rows.push(format!(
                    "- Extra dice: {}; {} extra, {} after the DR left{heals}",
                    parts.join(", "),
                    text(extra, "raw"),
                    text(extra, "applied")
                ));
            }
            for (key, title) in [("fury", "Fury"), ("crit_table", "Critical table")] {
                if truthy(get(key)) {
                    rows.push(format!("- {title}: `{}`", json_line(&e[key], true, &[])));
                }
            }
        } else if get("ability").is_some() {
            let cost = cost_text(e);
            rows.push(format!("- Window: {}; cost: {}", text(e, "time"), if cost.is_empty() { "none" } else { &cost }));
        } else {
            rows.push(format!("- Record: `{}`", json_line(e, false, &[])));
        }
    }
    if let Some(d) = action.decision.filter(|d| truthy(Some(d))) {
        let legal: Vec<String> = d.get("legal").and_then(Value::as_array).into_iter().flatten().map(py_str).collect();
        let legal = legal.join(", ");
        rows.push(format!("- Legal at this window: {}", if legal.is_empty() { "none" } else { &legal }));
        if let Some(Value::Object(rejected)) = d.get("rejected") {
            let order = T::Obj(policy(sheets, d.get("actor")).into_iter().map(|k| (k, T::Leaf)).collect());
            let refused: Vec<String> = ordered(rejected, &order)
                .into_iter()
                .filter(|k| rejected[*k].as_str() != Some("wrong form"))
                .map(|k| format!("{k} ({})", py_str(&rejected[k])))
                .collect();
            if !refused.is_empty() {
                rows.push(format!("- Not available: {}", refused.join("; ")));
            }
        }
    }
    let state = shown(&action.changes);
    if !state.is_empty() {
        let parts: Vec<String> =
            state.iter().map(|(k, a, b)| format!("{k} {} → {}", lv_str(a), lv_str(b))).collect();
        rows.push(format!("- State: {}", parts.join("; ")));
    }
    if rows.is_empty() {
        rows.push("- No dice, costs or state changes.".into());
    }
    rows
}

/// combat_log.faces.
fn faces(dice: &[Value]) -> String {
    if dice.is_empty() {
        return "none".into();
    }
    dice.iter().map(|f| format!("d{}={}", py_str(&f[0]), py_str(&f[1]))).collect::<Vec<_>>().join(", ")
}

/// `json.dumps` of a declaration, its keys in the order `approach` built them.
fn plan_text(plan: &Map<String, Value>) -> String {
    json_line(&Value::Object(plan.clone()), true, &["target", "move"])
}

/// combat_log.record and combat_log.markdown with the `approach` planner on
/// kernel turns: the combat-log page of one fight, and fight.winner.
fn chronicle(opening: &J, title: &str, planner: Planner) -> Result<(String, String), String> {
    let order = key_order(opening);
    let mut state = to_value(opening);
    let sheets = Rc::new(state.as_object_mut().and_then(|m| m.remove("sheets")).unwrap_or(Value::Null));
    let ids: Vec<String> =
        state["actors"].as_array().into_iter().flatten().map(|x| x["id"].as_str().unwrap_or("").to_string()).collect();
    let opened = digest(&state, &sheets);
    // The key order Python holds the state in (the sheets are never walked).
    let mut held = match opening {
        J::Obj(m) => T::Obj(
            m.iter().filter(|(k, _)| !turn::STATIC_KEYS.contains(&k.as_str())).map(|(k, x)| (k.clone(), T::of(x))).collect(),
        ),
        _ => T::Leaf,
    };
    let start = state.get("cursor").and_then(Value::as_u64).unwrap_or(0) as usize;
    let mut cursor = start;
    let mut body: Vec<String> = Vec::new();
    let mut turns = 0;
    let mut disarmed = false;
    while state["winner"].is_null() && turns < LIMIT {
        let mut accepted = false;
        let mut reasons = Vec::new();
        let plans = match planner {
            Planner::Approach => approach(&state, &sheets, &order)?,
            Planner::Pit => pit_choose(&state, &sheets, &order, PIT_MODE, disarmed)?,
        };
        for plan in plans {
            let mut reply = turn::run(state.clone(), Rc::clone(&sheets), plan.clone(), true, order.clone());
            if reply.get("rejected").is_none()
                && reply["checkpoints"]
                    .as_array()
                    .into_iter()
                    .flatten()
                    .any(|p| p["kind"] == "event" && p["payload"]["ability"] == "Weapon Disarm")
            {
                disarmed = true;
            }
            if let Some(why) = reply.get("unsupported") {
                return Err(refused("the kernel refused this fight", &py_str(why)));
            }
            let indices = |k: &str| -> Vec<usize> {
                reply.get(k).and_then(Value::as_array).into_iter().flatten().filter_map(|x| x.as_u64()).map(|x| x as usize).collect()
            };
            let (first, last) = (indices("entangled_first"), indices("entangled_last"));
            let started = reply.get("started").filter(|s| s.is_object());
            let begun = started.and_then(|s| s.get("checkpoint")).and_then(Value::as_u64);
            // Checkpoints before the turn-start effects keep the acting
            // unit's ongoing key where it was; from them on it is last.
            let orders = [
                snapshot(reference(&held, &state, None, &first, &last)),
                snapshot(reference(&held, &state, started, &first, &last)),
            ];
            let empty = Vec::new();
            let points = reply["checkpoints"].as_array().unwrap_or(&empty);
            let flats: Vec<Flat> = points
                .iter()
                .enumerate()
                .map(|(n, point)| Flat::of(&point["state"], &orders[usize::from(begun.is_some_and(|k| n as u64 >= k))]))
                .collect();
            fn drawn(point: &Value) -> &[Value] {
                point["dice"].as_array().map_or(&[], Vec::as_slice)
            }
            let mut steps = Vec::new();
            let mut seen = 0;
            for n in 1..points.len() {
                let point = &points[n];
                if point["kind"] == "exception" {
                    break;
                }
                let dice = drawn(point).get(seen..).unwrap_or(&[]);
                steps.push(Step {
                    cursor: cursor + seen,
                    dice,
                    changes: changes(&flats[n - 1], &flats[n], &ids),
                    event: (point["kind"] == "event").then(|| &point["payload"]),
                });
                seen = drawn(point).len();
            }
            if let Some(reason) = reply.get("rejected") {
                reasons.push(py_str(reason));
                let actor = points
                    .first()
                    .and_then(|p| p["local"]["i"].as_u64())
                    .and_then(|i| ids.get(i as usize).cloned())
                    .unwrap_or_else(|| "None".into());
                let spent = match (flats.first(), flats.last()) {
                    (Some(a), Some(b)) => changes(a, b, &ids),
                    _ => Vec::new(),
                };
                let discarded: Vec<String> = spent
                    .iter()
                    .filter(|(k, _, _)| k.contains(".left.") || k.ends_with(".hp"))
                    .map(|(k, a, b)| format!("{}: [{}, {}]", turn::python_repr(&json!(k)), lv_repr(a), lv_repr(b)))
                    .collect();
                let discarded =
                    if discarded.is_empty() { "none".to_string() } else { format!("{{{}}}", discarded.join(", ")) };
                body.extend([
                    format!(
                        "<details><summary><b>Rejected</b> {actor}: <code>{}</code>: {}</summary>",
                        plan_text(&plan),
                        py_str(reason)
                    ),
                    String::new(),
                    format!("- Dice drawn in the discarded copy: {}", faces(points.last().map_or(&[], drawn))),
                    format!("- Dice consumed from the tape: 0 (cursor stays at {cursor})"),
                    format!("- Resources and hit points changed in the discarded copy: {discarded}"),
                    "- Committed state unchanged: True".to_string(),
                    String::new(),
                    "</details>".to_string(),
                    String::new(),
                ]);
                continue;
            }
            let log = &reply["log"];
            let rolled = log["dice"].as_array().map_or(0, Vec::len);
            let declared = if plan.is_empty() { "scripted default".to_string() } else { format!("<code>{}</code>", plan_text(&plan)) };
            body.push(format!("### Round {}: {}", py_str(&log["round"]), py_str(&log["id"])));
            body.push(String::new());
            body.push(if rolled > 0 {
                format!("Declared {declared}; dice #{cursor} to #{}", cursor + rolled - 1)
            } else {
                format!("Declared {declared}; no dice")
            });
            body.push(String::new());
            for action in breakdown(&ids, &steps) {
                body.push(format!("<details><summary>{}</summary>", action.text));
                body.push(String::new());
                body.extend(details(&action, opening.get("sheets")));
                body.extend([String::new(), "</details>".to_string(), String::new()]);
            }
            drop(steps);
            cursor += rolled;
            held = shape(&reply["state"], &reference(&held, &state, started, &first, &last));
            state = reply.as_object_mut().and_then(|m| m.remove("state")).unwrap_or(Value::Null);
            turns += 1;
            accepted = true;
            break;
        }
        if !accepted {
            return Err(all_rejected(&reasons));
        }
    }
    let mut page = vec![
        format!("# {title}"),
        String::new(),
        format!(
            "Trace format `new-path-combat-trace/2`. Opening state `{}`, {} retained dice, final state `{}`. \
             Each line opens to its breakdown; `#n` is the die's position on the tape.",
            &opened[..12],
            cursor - start,
            &digest(&state, &sheets)[..12]
        ),
        String::new(),
    ];
    page.append(&mut body);
    Ok((page.join("\n") + "\n", winner(&state)))
}

// ------------------------------------------------------------ command line

const USAGE: &str = "usage: new-path-fight [--fighters DIR] A B [vs ...] [--seed N] [--count K] [--gap FEET] [--markdown] [--gm]\n\
       new-path-fight [--fighters DIR] --list\n\
Names before vs fight names after it; without vs the first name fights the rest.\n\
A+spell gives a fighter a spell, power, maneuver or feat from --list (several with more +);\n\
A+spell@creature names what a summoning spell brings.\n\
--markdown prints the full combat-log page with dice breakdowns.\n\
--gm pauses before the fight log so the GM can apply table-resolved effects.\n\
The fighter files come from: python fight.py --export-fighters [DIR]\n\
A sheet .json path fights once it is written with: python fight.py --export-fighters [DIR] --sheet PATH
\narik rilvyr is the dated measured pit with its scripted choices.
\nLeft to python fight.py: --python, and fights the kernel refuses.";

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
    /// `--gap FEET`: fight.py's opening distance between the sides.
    gap: i64,
    list: bool,
    markdown: bool,
    gm: bool,
    /// `--pit-plan FILE`: the pit planner's answers for recorded states.
    plan: Option<PathBuf>,
}

fn arguments() -> Result<Args, String> {
    let mut args = Args {
        dir: PathBuf::new(),
        fighters: Vec::new(),
        seed: 0,
        count: 1,
        gap: 5,
        list: false,
        markdown: false,
        gm: false,
        plan: None,
    };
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
            "--gap" => args.gap = value("--gap")?.parse().map_err(|_| "--gap needs a positive whole number")?,
            "--fighters" => dir = Some(PathBuf::from(value("--fighters")?)),
            "--pit-plan" => args.plan = Some(PathBuf::from(value("--pit-plan")?)),
            "-h" | "--help" => return Err(USAGE.into()),
            "--list" => args.list = true,
            "--markdown" => args.markdown = true,
            "--gm" => args.gm = true,
            "--python" | "--export-fighters" | "--sheet" => {
                return Err(format!("{flag} is python fight.py's; this command runs a named fight on the kernel"))
            }
            f if f.starts_with("--") => return Err(format!("unknown option {f}\n{USAGE}")),
            _ => {
                let fighter = if word.ends_with(".json") {
                    word
                } else if let Some((base, additions)) = word.split_once('+').filter(|(base, _)| base.ends_with(".json")) {
                    format!("{base}+{}", additions.to_lowercase())
                } else {
                    word.to_lowercase()
                };
                args.fighters.push(fighter);
            }
        }
    }
    if args.gap < 1 {
        return Err("--gap must be positive".into());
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
    for note in once(&opening.translation_notes) {
        out.push_str(&format!("Translated source: {note}\n"));
    }
    for note in once(&opening.table_notes) {
        out.push_str(&format!("GM applies at the table: {note}\n"));
    }
    for (name, notes) in &opening.notes {
        // fight.OWN_SOURCE_NOTES: a Codex or 40K card names its own source.
        let prefix = if name.starts_with("Codex ") || name.starts_with("40K ") { "" } else { "D35E " };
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

/// fight.py's `--gm` pause, Python's `input(prompt)`: what was printed so
/// far, the prompt, and a line read from standard input. The prompt goes to
/// standard output, or to standard error at an interactive console (where
/// CPython's console reader writes it). The GM applies the table-resolved
/// effects at the table; the fight below is the same fight.
fn pause(out: &mut String) -> Result<(), String> {
    use std::io::{IsTerminal, Write};
    const PROMPT: &str = "Apply the table-resolved effects above, then press Enter for the fight log. ";
    let console = std::io::stdin().is_terminal() && std::io::stdout().is_terminal();
    let mut stdout = std::io::stdout();
    let _ = stdout.write_all(out.as_bytes());
    out.clear();
    if console {
        let _ = stdout.flush();
        eprint!("{PROMPT}");
    } else {
        let _ = stdout.write_all(PROMPT.as_bytes());
        let _ = stdout.flush();
    }
    let mut answer = String::new();
    match std::io::stdin().read_line(&mut answer) {
        Ok(n) if n > 0 => Ok(()),
        // Python's input() raises EOFError; nothing more is printed.
        _ => Err("EOFError: EOF when reading a line (--gm waits for Enter on standard input)".into()),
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
    let pit = args.gap == 5 && both == CAMPAIGN && side_a[0] == "arik";
    let planner = if pit { Planner::Pit } else { Planner::Approach };
    let open = |seed: i64| if pit { pit_opening(&args.dir, seed) } else { build(&args.dir, &side_a, &side_b, seed, args.gap) };
    let title = format!("{} vs {}", side_a.join(" and "), side_b.join(" and "));
    let mut out = String::new();
    if args.count == 1 {
        let opening = open(args.seed)?;
        // The log, as fight.py prints it: combat_log.markdown's page or fight.prose.
        let (log, winner) = if args.markdown {
            chronicle(&opening.state, &format!("{title}, seed {}", args.seed), planner)?
        } else {
            let outcome = run(&opening.state, planner)?;
            (outcome.lines.join("\n"), outcome.winner)
        };
        out.push_str(&opening.printed);
        if !opening.skipped.is_empty() {
            out.push_str(&format!("unresolved, skipped: {}\n", opening.skipped.join("; ")));
        }
        notes(&mut out, &opening);
        if args.gm && !opening.table_notes.is_empty() {
            pause(&mut out)?;
        }
        out.push_str(&format!("{title}, seed {}, on the Rust kernel\n\n", args.seed));
        out.push_str(&log);
        out.push_str(&format!("\n\nWinner: {winner}\n"));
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
