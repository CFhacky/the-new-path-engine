//! Evaluate responses composed by the GM for an unanticipated request.
use super::{arr, has, s, R, V};
use serde_json::json;
use std::collections::{BTreeMap, BTreeSet};

fn current_beliefs(profile: &V, episodes: &[V]) -> Result<BTreeMap<String, V>, String> {
    let mut beliefs = BTreeMap::new();
    for record in arr(profile, "beliefs")? {
        beliefs.insert(
            s(record, "fact")?.to_owned(),
            json!({
                "value":record["value"], "basis":"profile", "source":profile["source"]
            }),
        );
    }
    for record in episodes.iter().filter(|r| r["kind"] == "belief") {
        beliefs.insert(
            s(record, "fact")?.to_owned(),
            json!({
                "value":record["value"], "basis":record["basis"], "event_id":record["event_id"],
                "source":record["source"], "at":record["at"]
            }),
        );
    }
    Ok(beliefs)
}

fn motives<'a>(option: &'a V, key: &str, profile: &V) -> Result<BTreeSet<&'a str>, String> {
    let mut result = BTreeSet::new();
    for entry in arr(option, key)? {
        let tag = entry
            .as_str()
            .ok_or("Supply a profile value or obligation")?;
        if !has(&profile["values"], tag) && !has(&profile["obligations"], tag) {
            return Err(format!("Unknown motive: {tag}"));
        }
        result.insert(tag);
    }
    Ok(result)
}

pub fn evaluate(profile: &V, episodes: &[V], ask: &V) -> R {
    let beliefs = current_beliefs(profile, episodes)?;
    if ask.get("responses").is_none() {
        return Ok(json!({
            "status":"consider_responses", "audience":"gm", "topic":ask["topic"],
            "next_tool":"decide_npc", "name":profile["name"], "work":profile["work"],
            "activity":profile["activity"], "values":profile["values"], "obligations":profile["obligations"],
            "limits":profile["limits"], "contacts":profile["contacts"], "beliefs":beliefs,
            "observations":episodes.iter().filter(|r| r["kind"]=="observation").collect::<Vec<_>>(),
            "instructions":"Continue privately in this turn. Compose plausible responses for this person, including a limited answer, counteroffer or refusal. Call decide_npc with the same request and ask.responses. Each response needs action, requires (array of {fact,value,basis}; basis is firsthand, hearsay, inference, or any), serves and conflicts (exact personal motives), and cost (none, minor, or substantial). Gate assertions on their evidence. A direct witness claim needs firsthand evidence. Weigh only established circumstances. Narrate the selected response.",
            "action":null, "committed":false, "ruling_required":false
        }));
    }
    let options = arr(ask, "responses")?;
    if options.len() < 2 || options.len() > 12 {
        return Err("Supply two to twelve distinct plausible responses".into());
    }
    let mut names = BTreeSet::new();
    let mut ranked = vec![];
    let mut assessed = vec![];
    for option in options {
        let name = s(option, "action")?;
        if !names.insert(name) {
            return Err(format!("Duplicate response: {name}"));
        }
        let serves = motives(option, "serves", profile)?;
        let conflicts = motives(option, "conflicts", profile)?;
        if !serves.is_disjoint(&conflicts) {
            return Err("One motive cannot both support and oppose the same response".into());
        }
        let cost = match s(option, "cost")? {
            "none" => 0,
            "minor" => 1,
            "substantial" => 2,
            _ => return Err("Cost must be none, minor, or substantial".into()),
        };
        let mut missing = vec![];
        let mut evidence = BTreeMap::new();
        for condition in arr(option, "requires")? {
            let fact = s(condition, "fact")?;
            let expected = condition["value"]
                .as_bool()
                .ok_or("A required fact needs a boolean value")?;
            let basis = super::one(
                condition,
                "basis",
                &["any", "firsthand", "hearsay", "inference"],
            )?;
            match beliefs.get(fact) {
                Some(saved)
                    if saved["value"] == expected
                        && (basis == "any" || saved["basis"] == basis) =>
                {
                    evidence.insert(fact, saved);
                }
                _ => missing.push(condition),
            }
        }
        let breaks: Vec<_> = conflicts
            .iter()
            .filter(|m| has(&profile["obligations"], m))
            .collect();
        // Published deliberation convention only. No character-sheet modifier or dice cost.
        let score = serves.len() as i32 - conflicts.len() as i32 - cost;
        if missing.is_empty() && breaks.is_empty() {
            ranked.push((score, name));
        }
        assessed.push(json!({"action":name, "missing_or_contradicted":missing,
            "evidence":evidence,"conflicting_obligations":breaks, "serves":serves,
            "conflicts":conflicts,"cost":option["cost"],"score":score}));
    }
    let best = ranked.iter().map(|(score, _)| *score).max();
    let winners: Vec<_> = ranked
        .iter()
        .filter(|(score, _)| Some(*score) == best)
        .map(|(_, name)| *name)
        .collect();
    Ok(
        json!({"status":if winners.len()==1{"decided"}else{"unresolved"},
        "action":if winners.len()==1{Some(winners[0])}else{None}, "feasible":winners,
        "assessed":assessed,"committed":false,"ruling_required":winners.len()!=1}),
    )
}
