use serde::Deserialize;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Acquisition {
    level: u8,
    learn: String,
    replace: Option<String>,
    rank: Option<u8>,
    discipline: String,
    stance: bool,
    prerequisite: Option<(usize, String)>,
}

// Fighter levels in this supported ledger precede the first Warblade level.
pub fn prepare(
    fighter: u32,
    warblade: u8,
    history: Vec<Acquisition>,
    prepared: Vec<String>,
    limit: usize,
) -> Result<Value, String> {
    const KNOWN: [usize; 9] = [0, 3, 4, 5, 5, 6, 6, 7, 7];
    if !(1..=8).contains(&warblade) {
        return Err("unsupported Warblade progression".into());
    }
    let mut known: BTreeMap<String, String> = BTreeMap::new();
    let mut stances: BTreeMap<String, String> = BTreeMap::new();
    let mut exchanges: BTreeSet<u8> = BTreeSet::new();
    let mut checks: Vec<Value> = Vec::new();
    let mut last: u8 = 0;
    for step in history {
        let level = step.level;
        if level < last || !(1..=warblade).contains(&level) {
            return Err("acquisition order".into());
        }
        last = level;
        let name = step.learn;
        if known.contains_key(&name) || stances.contains_key(&name) {
            return Err(format!("duplicate acquisition {name}"));
        }
        let initiator = u32::from(level) + fighter / 2;
        let rank = step
            .rank
            .ok_or_else(|| format!("initiator level too low for {name}"))?;
        if u32::from(rank) > initiator.div_ceil(2) {
            return Err(format!("initiator level too low for {name}"));
        }
        if step.stance && stances.is_empty() && rank != 1 {
            return Err("first stance must be level one".into());
        }
        if let Some(old) = step.replace {
            if step.stance
                || !matches!(level, 4 | 6 | 8)
                || !exchanges.insert(level)
                || known.remove(&old).is_none()
            {
                return Err("illegal exchange".into());
            }
        }
        let mut support: Vec<String> = Vec::new();
        let mut required = 0;
        if let Some((count, discipline)) = step.prerequisite {
            required = count;
            support = known
                .iter()
                .chain(&stances)
                .filter(|(_, school)| *school == &discipline)
                .map(|(key, _)| key.clone())
                .collect();
            support.sort();
            if support.len() < required {
                return Err(format!("discipline prerequisite {name}"));
            }
        }
        if step.stance {
            stances.insert(name, step.discipline);
        } else {
            known.insert(name, step.discipline);
        }
        let stance_limit = if level < 4 { 1 } else { 2 };
        if known.len() > KNOWN[usize::from(level)] || stances.len() > stance_limit {
            return Err("too many acquisitions".into());
        }
        checks.push(json!({"initiator":initiator, "required":required, "support":support}));
    }
    if prepared.len() > limit.min(if warblade < 5 { 3 } else { 4 })
        || prepared.iter().collect::<BTreeSet<_>>().len() != prepared.len()
        || prepared.iter().any(|name| !known.contains_key(name))
    {
        return Err("illegal preparation".into());
    }
    Ok(json!({"known":known.into_keys().collect::<Vec<_>>(),
              "stances":stances.into_keys().collect::<Vec<_>>(), "checks":checks}))
}
