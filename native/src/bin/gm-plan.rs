//! Read-only adventure dependency evaluation. One versioned JSON request per line.
use serde::{Deserialize, Serialize};
use serde_json::json;
use std::collections::{BTreeMap, BTreeSet};
use std::io::{self, BufRead};

#[derive(Deserialize)]
struct Scene {
    #[serde(default)]
    requires: BTreeMap<String, bool>,
    #[serde(default)]
    after: Vec<String>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    version: u8,
    scope: String,
    facts: BTreeMap<String, Option<bool>>,
    scenes: BTreeMap<String, Scene>,
    completed: BTreeSet<String>,
}

#[derive(Clone, Serialize)]
struct Evaluation {
    status: &'static str,
    failed: Vec<String>,
    unverified: Vec<String>,
    predecessors: BTreeMap<String, &'static str>,
}

fn inspect(
    key: &str,
    request: &Request,
    visiting: &mut BTreeSet<String>,
    reports: &mut BTreeMap<String, Evaluation>,
) -> Result<&'static str, String> {
    if let Some(report) = reports.get(key) {
        return Ok(report.status);
    }
    let scene = request.scenes.get(key).ok_or_else(|| format!("Missing scene {key}"))?;
    if !visiting.insert(key.to_owned()) {
        return Err(format!("Missing scene or circular dependency at {key}"));
    }
    if visiting.len() > 512 {
        return Err("Dependency path exceeds 512 scenes".into());
    }
    let mut failed = vec![];
    let mut unverified = vec![];
    for (name, expected) in &scene.requires {
        match request.facts.get(name) {
            Some(Some(value)) if value != expected => failed.push(name.clone()),
            Some(None) => unverified.push(name.clone()),
            Some(Some(_)) => (),
            None => return Err(format!("Unknown condition {name}")),
        }
    }
    let mut predecessors = BTreeMap::new();
    for parent in &scene.after {
        predecessors.insert(parent.clone(), inspect(parent, request, visiting, reports)?);
    }
    let status = if request.completed.contains(key) {
        "assumed_complete"
    } else if !failed.is_empty() || predecessors.values().any(|s| *s == "blocked") {
        "blocked"
    } else if !unverified.is_empty() || predecessors.values().any(|s| *s == "needs_evidence") {
        "needs_evidence"
    } else if predecessors.values().any(|s| *s != "assumed_complete") {
        "reachable_after_predecessors"
    } else {
        "available"
    };
    visiting.remove(key);
    reports.insert(key.into(), Evaluation {status, failed, unverified, predecessors});
    Ok(status)
}

fn evaluate(line: &str) -> Result<serde_json::Value, String> {
    let request: Request = serde_json::from_str(line).map_err(|err| err.to_string())?;
    if request.version != 1 || request.scope != "preview" {
        return Err("Unsupported planning version or scope".into());
    }
    if request.completed.iter().any(|id| !request.scenes.contains_key(id)) {
        return Err("Unknown completed scene".into());
    }
    let mut reports = BTreeMap::new();
    let mut visiting = BTreeSet::new();
    for key in request.scenes.keys() {
        inspect(key, &request, &mut visiting, &mut reports)?;
    }
    Ok(json!({"version": 1, "scenes": reports}))
}

fn main() -> io::Result<()> {
    for line in io::stdin().lock().lines() {
        let reply = evaluate(&line?).unwrap_or_else(|error| json!({"error": error}));
        println!("{reply}");
    }
    Ok(())
}
